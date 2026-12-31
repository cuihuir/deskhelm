package update

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

func TestOnlyAVerifiedInstallerOfThisProjectIsKept(t *testing.T) {
	t.Setenv("TMPDIR", t.TempDir())
	installer := "installer"
	var reply string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/latest" {
			fmt.Fprint(w, reply)
			return
		}
		fmt.Fprint(w, installer)
	}))
	defer server.Close()
	source := Source{server.Client(), server.URL + "/latest", server.URL + "/files/", "DeskHelm-{version}-setup.exe"}
	good := fmt.Sprintf("%x", sha256.Sum256([]byte(installer)))
	body := func(tag, url, digest string, size int) string {
		return fmt.Sprintf(`{"tag_name":%q,"assets":[{"name":"DeskHelm-1.2.3-setup.exe","state":"uploaded","browser_download_url":%q,"digest":"sha256:%s","size":%d}]}`, tag, url, digest, size)
	}
	url := server.URL + "/files/v1.2.3/DeskHelm-1.2.3-setup.exe"
	reply = body("v1.2.3", url, good, len(installer))
	release, err := source.Check(context.Background())
	if err != nil || release.Version != "1.2.3" {
		t.Fatal(release, err)
	}
	path, err := source.Download(context.Background(), release)
	if data, _ := os.ReadFile(path); err != nil || string(data) != installer {
		t.Fatal(err)
	}
	os.Remove(path)
	for name, bad := range map[string]string{
		"elsewhere": body("v1.2.3", "https://example.invalid/DeskHelm-1.2.3-setup.exe", good, 9),
		"tag":       body("nightly", url, good, 9),
		"no digest": body("v1.2.3", url, "", 9),
		"old name":  strings.ReplaceAll(body("v1.2.3", url, good, 9), "DeskHelm-1.2.3-setup", "DeskHelm-1.2.2-setup"),
		"no asset":  `{"tag_name":"v1.2.3","assets":[]}`,
		"draft":     `{"tag_name":"v1.2.3","draft":true}`,
	} {
		reply = bad
		if _, err := source.Check(context.Background()); err == nil {
			t.Error("accepted: ", name)
		}
	}
	for _, change := range []func(*Release){
		func(r *Release) { r.digest = good[1:] + "0" }, func(r *Release) { r.size-- }, func(r *Release) { r.size++ },
	} {
		wrong := *release
		change(&wrong)
		if _, err := source.Download(context.Background(), &wrong); err == nil {
			t.Error("kept a file that does not match")
		}
	}
	if left, _ := os.ReadDir(os.TempDir()); len(left) != 0 {
		t.Error("left files behind")
	}
}

func TestVersionsCompareByNumber(t *testing.T) {
	for _, c := range []struct {
		a, b string
		want bool
	}{{"0.14.0", "0.13.0", true}, {"0.10.0", "0.9.9", true}, {"0.13.0", "0.13.0", false}, {"0.12.9", "0.13.0", false}, {"1.0.0", "", false}, {"x", "0.1.0", false}} {
		if Newer(c.a, c.b) != c.want {
			t.Error(c)
		}
	}
}

func TestAUsedUpQuotaIsExplainedWithItsEnd(t *testing.T) {
	reset := time.Now().Add(20 * time.Minute)
	status, remaining := http.StatusForbidden, "0"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-RateLimit-Remaining", remaining)
		w.Header().Set("X-RateLimit-Reset", fmt.Sprint(reset.Unix()))
		w.WriteHeader(status)
	}))
	defer server.Close()
	source := Source{server.Client(), server.URL, server.URL, ""}
	_, err := source.Check(context.Background())
	if !errors.As(err, new(Limited)) || !strings.Contains(err.Error(), reset.Add(time.Minute).Format("15:04")) {
		t.Error(err)
	}
	// Any other refusal is not a used-up quota.
	remaining = "12"
	if _, err := source.Check(context.Background()); err == nil || errors.As(err, new(Limited)) {
		t.Error(err)
	}
	status = http.StatusTooManyRequests
	if _, err := source.Check(context.Background()); !errors.As(err, new(Limited)) {
		t.Error(err)
	}
}

func TestNotesComeFromTheSectionInTheInterfaceLanguage(t *testing.T) {
	defer lang.Use(lang.System)
	release := Release{Body: "# DeskHelm 1.2.3\r\n\r\n- Outside\r\n## English\r\n\r\n- **Faster.** See [the guide](https://example.org/a) and `deskhelm`.\r\nParagraph\r\n- \r\n" +
		"## 简体中文\r\n\r\n- **更快**：见[指南](https://example.org/b)。\r\n- 第二项\r\n## Downloads / 下载\r\n\r\n- Android\r\n"}
	lang.Use(lang.English)
	if notes := release.Notes(); !slices.Equal(notes, []string{"Faster. See the guide and deskhelm."}) {
		t.Error(notes)
	}
	lang.Use(lang.Chinese)
	if notes := release.Notes(); !slices.Equal(notes, []string{"更快：见指南。", "第二项"}) {
		t.Error(notes)
	}
	release.Body = "## 简体中文\n" + strings.Repeat("- "+strings.Repeat("字", 700)+"\n", 20)
	if notes := release.Notes(); len(notes) != 12 || len([]rune(notes[0])) != 601 {
		t.Error(len(notes))
	}
}
