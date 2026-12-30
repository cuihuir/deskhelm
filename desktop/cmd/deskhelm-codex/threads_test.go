package main

import (
	"encoding/json"
	"testing"
)

func TestAThreadFollowsTheDirectoryOfARequest(t *testing.T) {
	const home = `C:\\Work\\Demo`
	for _, test := range []struct {
		params string
		stays  bool
		known  bool
	}{
		{`{}`, true, true},
		{`{"environments":[]}`, true, true},
		{`{"environments":[{"cwd":"c:/work/demo/"}]}`, true, true},
		{`{"cwd":"\\\\?\\C:\\Work\\Demo","runtimeWorkspaceRoots":["D:\\other"]}`, true, true},
		{`{"environments":[{"cwd":"D:\\new"}]}`, false, true},
		{`{"environments":[{"cwd":"D:\\new"},{"cwd":"E:\\new"}]}`, true, false},
		{`{"environments":[{"id":"cloud"}]}`, true, false},
		{`{"environments":"later"}`, true, false},
	} {
		_, opened := openThread(json.RawMessage(`{"cwd":"` + home + `","thread":{"id":"t","cwd":"` + home + `"}}`))
		before := opened.cwd
		var params workspaceParams
		if err := json.Unmarshal([]byte(test.params), &params); err != nil {
			t.Fatal(err)
		}
		if known := opened.follow(&params); known != test.known || (opened.cwd == before) != test.stays {
			t.Errorf("%s: known %v, now in %q", test.params, known, opened.cwd)
		}
		var result, thread string
		json.Unmarshal(opened.result["cwd"], &result)
		json.Unmarshal(opened.fields["cwd"], &thread)
		if result != opened.cwd || thread != opened.cwd {
			t.Errorf("%s: a later host is told %q and %q", test.params, result, thread)
		}
	}
}
