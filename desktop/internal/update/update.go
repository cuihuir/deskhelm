// Package update finds a newer DeskHelm release and fetches its installer
// (ADR 0081). It installs nothing by itself.
package update

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// Page always shows the latest release, also while the API refuses requests.
const Page = repository + "latest"

const (
	repository   = "https://github.com/cuihuir/deskhelm/releases/"
	latest       = "https://api.github.com/repos/cuihuir/deskhelm/releases/latest"
	maxReply     = 1 << 20
	maxInstaller = 200 << 20
	maxNotes     = 12
	maxNote      = 600
)

// Release is a published version and, where this system has one, its installer.
type Release struct {
	Version string
	Page    string
	Body    string // the published description, in Markdown
	url     string
	digest  string
	size    int64
}

var markdown = regexp.MustCompile(`\*\*|` + "`" + `|\[([^\]]*)\]\([^)]*\)`)

// Notes lists what the release changes, in the language of the interface.
func (r *Release) Notes() []string {
	wanted := lang.ChineseName
	if lang.Current() == lang.English {
		wanted = lang.EnglishName
	}
	var notes []string
	inside := false
	for _, line := range strings.Split(r.Body, "\n") {
		if heading, ok := strings.CutPrefix(line, "## "); ok {
			inside = strings.TrimSpace(heading) == wanted
			continue
		}
		item, ok := strings.CutPrefix(line, "- ")
		if item = strings.TrimSpace(markdown.ReplaceAllString(item, "$1")); !inside || !ok || item == "" || len(notes) == maxNotes {
			continue
		}
		if letters := []rune(item); len(letters) > maxNote {
			item = string(letters[:maxNote]) + "…"
		}
		notes = append(notes, item)
	}
	return notes
}

// Source is where releases come from. Tests replace its fields.
type Source struct {
	Client *http.Client
	Latest string
	Files  string // the prefix every download must have
	Asset  string // names the installer of a {version}; empty where updates are installed by hand
}

func GitHub(asset string) Source {
	return Source{&http.Client{Timeout: 20 * time.Minute}, latest, repository + "download/", asset}
}

// Limited is GitHub's refusal once a network has used its free requests.
type Limited struct{ lang.Text }

func limited(response *http.Response) (Limited, bool) {
	status, header := response.StatusCode, response.Header
	if status != http.StatusTooManyRequests && (status != http.StatusForbidden || header.Get("X-RateLimit-Remaining") != "0") {
		return Limited{}, false
	}
	// GitHub counts by the hour and says when the next one starts.
	reset := time.Now().Add(time.Hour)
	if seconds, err := strconv.ParseInt(header.Get("X-RateLimit-Reset"), 10, 64); err == nil {
		if named := time.Unix(seconds, 0); named.After(time.Now()) && named.Before(reset.Add(time.Minute)) {
			reset = named
		}
	}
	return Limited{lang.New("DeskHelm 是免费开源项目，通过 GitHub 的免费接口查询更新。这个接口限制每个网络每小时的查询次数，你所在的网络暂时用完了，软件本身没有问题。请在 %s 后再试，也可以从下方链接查看新版本。", reset.Add(time.Minute).Format("15:04"))}, true
}

func (s Source) get(ctx context.Context, url string) (*http.Response, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	request.Header.Set("User-Agent", "DeskHelm")
	response, err := s.Client.Do(request)
	if err != nil {
		return nil, lang.New("无法连接 GitHub，请稍后再试。")
	}
	if response.StatusCode != http.StatusOK {
		response.Body.Close()
		if refusal, ok := limited(response); ok {
			return nil, refusal
		}
		return nil, lang.New("GitHub 没有返回更新信息（%d）。", response.StatusCode)
	}
	return response, nil
}

// Check returns the latest stable release. It downloads nothing.
func (s Source) Check(ctx context.Context) (*Release, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	response, err := s.get(ctx, s.Latest)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	var body struct {
		Tag        string `json:"tag_name"`
		Body       string `json:"body"`
		Draft      bool   `json:"draft"`
		Prerelease bool   `json:"prerelease"`
		Assets     []struct {
			Name   string `json:"name"`
			State  string `json:"state"`
			URL    string `json:"browser_download_url"`
			Digest string `json:"digest"`
			Size   int64  `json:"size"`
		} `json:"assets"`
	}
	invalid := lang.New("GitHub 返回了无法识别的更新信息。")
	if json.NewDecoder(io.LimitReader(response.Body, maxReply)).Decode(&body) != nil || body.Draft || body.Prerelease {
		return nil, invalid
	}
	version, tagged := strings.CutPrefix(body.Tag, "v")
	if _, ok := parts(version); !tagged || !ok {
		return nil, invalid
	}
	release := &Release{Version: version, Page: repository + "tag/" + body.Tag, Body: body.Body}
	if s.Asset == "" {
		return release, nil
	}
	name := strings.ReplaceAll(s.Asset, "{version}", version)
	for _, asset := range body.Assets {
		digest, hashed := strings.CutPrefix(asset.Digest, "sha256:")
		if asset.Name == name && asset.State == "uploaded" && hashed && len(digest) == 64 &&
			asset.URL == s.Files+body.Tag+"/"+name && asset.Size > 0 && asset.Size <= maxInstaller {
			release.url, release.digest, release.size = asset.URL, digest, asset.Size
			return release, nil
		}
	}
	return nil, lang.New("新版本还没有可用的安装包，请稍后再试。")
}

// Download writes the verified installer to a new private file.
func (s Source) Download(ctx context.Context, release *Release) (string, error) {
	response, err := s.get(ctx, release.url)
	if err != nil {
		return "", err
	}
	defer response.Body.Close()
	file, err := os.CreateTemp("", "DeskHelm-Setup-*.exe")
	if err != nil {
		return "", lang.New("无法保存安装包。")
	}
	sum := sha256.New()
	written, err := io.Copy(io.MultiWriter(file, sum), io.LimitReader(response.Body, release.size+1))
	if closed := file.Close(); err == nil {
		err = closed
	}
	switch {
	case err != nil:
		err = lang.New("下载中断，请重试。")
	case written != release.size || hex.EncodeToString(sum.Sum(nil)) != release.digest:
		err = lang.New("安装包校验不一致，没有安装。")
	default:
		return file.Name(), nil
	}
	os.Remove(file.Name())
	return "", err
}

// Newer reports whether version a is later than b. Anything unusual is not.
func Newer(a, b string) bool {
	left, ok := parts(a)
	right, known := parts(b)
	if !ok || !known {
		return false
	}
	for index := range left {
		if left[index] != right[index] {
			return left[index] > right[index]
		}
	}
	return false
}

func parts(version string) (numbers [3]int, ok bool) {
	fields := strings.Split(version, ".")
	if len(fields) != 3 {
		return numbers, false
	}
	for index, field := range fields {
		value, err := strconv.ParseUint(field, 10, 16)
		if err != nil {
			return numbers, false
		}
		numbers[index] = int(value)
	}
	return numbers, true
}
