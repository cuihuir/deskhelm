package desktop

import "strings"

// lanAllowed reads the firewall's stored rules. Windows adds a blocking rule
// of its own when its question goes unanswered, and that one wins.
func lanAllowed(rules []string, program string) bool {
	allowed := false
	for _, rule := range rules {
		fields := map[string]string{}
		for _, part := range strings.Split(rule, "|") {
			if name, value, found := strings.Cut(part, "="); found {
				fields[strings.ToLower(name)] = value
			}
		}
		if !strings.EqualFold(fields["app"], program) || !strings.EqualFold(fields["dir"], "In") ||
			!strings.EqualFold(fields["active"], "TRUE") {
			continue
		}
		if strings.EqualFold(fields["action"], "Block") {
			return false
		}
		// The one this program adds holds on every network; Windows' own may not.
		allowed = allowed || strings.EqualFold(fields["action"], "Allow") && fields["profile"] == ""
	}
	return allowed
}

// firewallCommands replace every inbound rule of the program with one that
// admits the local network alone.
func firewallCommands(program string) [][]string {
	return [][]string{
		{"advfirewall", "firewall", "delete", "rule", "name=all", "dir=in", "program=" + program},
		{"advfirewall", "firewall", "add", "rule", "name=DeskHelm", "dir=in", "action=allow", "program=" + program,
			"protocol=TCP", "remoteip=localsubnet", "profile=any", "enable=yes"},
	}
}
