package main

import (
	"bytes"
	"encoding/json"
	"path/filepath"
	"strings"
)

const threadLimit = 256 << 10

// workspaceParams is what a request says about its thread and workspace.
type workspaceParams struct {
	ThreadID     string          `json:"threadId,omitempty"`
	Cwd          *string         `json:"cwd,omitempty"`
	Environments json.RawMessage `json:"environments,omitempty"`
}

// thread is an open thread's selection result without its history.
type thread struct {
	result map[string]json.RawMessage
	fields map[string]json.RawMessage
	turn   string // the turn in progress
	cwd    string
}

type turnHead struct {
	ID     string `json:"id"`
	Status string `json:"status"`
}

func given(value json.RawMessage) bool {
	return len(value) > 0 && !bytes.Equal(bytes.TrimSpace(value), []byte("null"))
}

func openThread(raw json.RawMessage) (string, *thread) {
	opened := &thread{}
	var id string
	if json.Unmarshal(raw, &opened.result) != nil || json.Unmarshal(opened.result["thread"], &opened.fields) != nil ||
		json.Unmarshal(opened.fields["id"], &id) != nil || id == "" || len(id) > 512 {
		return "", nil
	}
	var page struct {
		Data []json.RawMessage `json:"data"`
	}
	var turns, candidates []json.RawMessage
	if json.Unmarshal(opened.result["initialTurnsPage"], &page) == nil && len(page.Data) > 0 {
		candidates = append(candidates, page.Data[0])
	}
	if json.Unmarshal(opened.fields["turns"], &turns) == nil && len(turns) > 0 {
		candidates = append(candidates, turns[len(turns)-1])
	}
	for _, candidate := range candidates {
		var head turnHead
		if json.Unmarshal(candidate, &head) == nil && head.Status == "inProgress" && head.ID != "" && len(head.ID) <= 512 {
			opened.turn = head.ID
			break
		}
	}
	delete(opened.result, "initialTurnsPage")
	delete(opened.result, "thread")
	delete(opened.fields, "turns")
	size := 0
	for _, part := range []map[string]json.RawMessage{opened.result, opened.fields} {
		for name, value := range part {
			size += len(name) + len(value) + 4
		}
	}
	if size > threadLimit {
		return "", nil
	}
	cwd := opened.result["cwd"]
	if !given(cwd) {
		cwd = opened.fields["cwd"]
	}
	_ = json.Unmarshal(cwd, &opened.cwd)
	return id, opened
}

// follow keeps the thread at the directory a request of the app names, so a
// host that starts later finds it there. It reports false when the request
// names no single directory.
func (t *thread) follow(params *workspaceParams) bool {
	var named []string
	if given(params.Environments) && !emptyList(params.Environments) {
		environments := environmentDirectories(params.Environments)
		if len(environments) == 0 {
			return false
		}
		for _, environment := range environments {
			if environment.Cwd == nil || *environment.Cwd == "" {
				return false
			}
			named = append(named, *environment.Cwd)
		}
	}
	if params.Cwd != nil {
		named = append(named, *params.Cwd)
	}
	for _, cwd := range named {
		if !sameDirectory(cwd, named[0]) {
			return false
		}
	}
	if len(named) == 0 || sameDirectory(named[0], t.cwd) {
		return true
	}
	t.cwd = filepath.Clean(named[0])
	cwd, err := json.Marshal(t.cwd)
	if err != nil {
		return false
	}
	t.result["cwd"], t.fields["cwd"] = cwd, cwd
	// Its access is unknown until Codex reports it.
	delete(t.result, "approvalsReviewer")
	return true
}

func emptyList(raw json.RawMessage) bool {
	var list []json.RawMessage
	return json.Unmarshal(raw, &list) == nil && len(list) == 0
}

// sameDirectory compares spellings. The app keeps its own; Codex rewrites it.
func sameDirectory(left, right string) bool { return plainPath(left) == plainPath(right) }

func plainPath(path string) string {
	slashed := strings.ReplaceAll(path, `\`, "/")
	if rest, ok := strings.CutPrefix(slashed, "//?/UNC/"); ok {
		slashed = "//" + rest
	} else {
		slashed = strings.TrimPrefix(slashed, "//?/")
	}
	drive := len(slashed) >= 2 && slashed[1] == ':' && (len(slashed) == 2 || slashed[2] == '/')
	if drive || strings.HasPrefix(slashed, "//") {
		// Windows ignores case and takes either slash.
		return strings.ToLower(strings.TrimRight(slashed, "/"))
	}
	if trimmed := strings.TrimRight(path, "/"); trimmed != "" {
		return trimmed
	}
	return path
}

type environmentDirectory struct {
	Cwd *string `json:"cwd"`
}

func environmentDirectories(raw json.RawMessage) []environmentDirectory {
	var environments []environmentDirectory
	if json.Unmarshal(raw, &environments) != nil {
		return nil
	}
	return environments
}

func (t *thread) envelope() []byte {
	fields := make(map[string]any, len(t.fields)+1)
	for name, value := range t.fields {
		fields[name] = value
	}
	turns := []turnHead{}
	if t.turn != "" {
		turns = append(turns, turnHead{t.turn, "inProgress"})
	}
	fields["turns"] = turns
	result := make(map[string]any, len(t.result)+1)
	for name, value := range t.result {
		result[name] = value
	}
	result["thread"] = fields
	line, err := json.Marshal(map[string]any{"type": "thread", "result": result})
	if err != nil {
		return nil
	}
	return append(line, '\n')
}
