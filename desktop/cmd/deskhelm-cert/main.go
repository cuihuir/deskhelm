// deskhelm-cert makes and checks the LAN listener's TLS identity for the
// connection service on Windows, which has no openssl command (ADR 0079).
//
//	deskhelm-cert create IPV4   writes the certificate and its key to stdout
//	deskhelm-cert verify IPV4   checks the certificate read from stdin
//
// The key leaves only through stdout, which the service reads from a pipe.
package main

import (
	"fmt"
	"io"
	"os"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/identity"
)

func run(arguments []string, input io.Reader, output io.Writer) error {
	if len(arguments) != 2 {
		return fmt.Errorf("usage: deskhelm-cert create|verify IPV4")
	}
	switch arguments[0] {
	case "create":
		data, err := identity.Create(arguments[1], time.Now())
		if err != nil {
			return err
		}
		_, err = output.Write(data)
		return err
	case "verify":
		data, err := io.ReadAll(io.LimitReader(input, identity.Limit+1))
		if err != nil {
			return err
		}
		if len(data) > identity.Limit {
			return fmt.Errorf("the certificate is too large")
		}
		return identity.Verify(data, arguments[1], time.Now())
	}
	return fmt.Errorf("usage: deskhelm-cert create|verify IPV4")
}

func main() {
	if err := run(os.Args[1:], os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "deskhelm-cert:", err)
		os.Exit(1)
	}
}
