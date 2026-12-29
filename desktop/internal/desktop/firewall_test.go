package desktop

import "testing"

func TestOnlyAnUnblockedRuleForEveryNetworkAdmitsPhones(t *testing.T) {
	const program = `C:\Users\a\DeskHelm\python\python.exe`
	const head = "v2.33|"
	ours := head + "Action=Allow|Active=TRUE|Dir=In|Protocol=6|RA4=LocalSubnet|App=" + program + "|Name=DeskHelm|"
	block := head + `Action=Block|Active=TRUE|Dir=In|Protocol=6|Profile=Public|App=c:\users\a\deskhelm\python\python.exe|Name=python.exe|`
	cases := []struct {
		name  string
		rules []string
		want  bool
	}{
		{"none", nil, false},
		{"ours", []string{ours}, true},
		{"Windows' block wins", []string{ours, block}, false},
		{"another program", []string{head + `Action=Allow|Active=TRUE|Dir=In|App=C:\other.exe|`}, false},
		{"private networks only", []string{head + "Action=Allow|Active=TRUE|Dir=In|Profile=Private|App=" + program + "|"}, false},
		{"turned off", []string{head + "Action=Allow|Active=FALSE|Dir=In|App=" + program + "|"}, false},
	}
	for _, c := range cases {
		if got := lanAllowed(c.rules, program); got != c.want {
			t.Errorf("%s: %v", c.name, got)
		}
	}
}
