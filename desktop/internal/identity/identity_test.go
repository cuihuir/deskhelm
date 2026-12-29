package identity

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/tls"
	"crypto/x509"
	"encoding/pem"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

const host = "192.168.7.9"

func leaf(t *testing.T, data []byte) *x509.Certificate {
	t.Helper()
	block, _ := pem.Decode(data)
	cert, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		t.Fatal(err)
	}
	return cert
}

func TestCreatedIdentityIsTheExpectedLeaf(t *testing.T) {
	now := time.Now()
	data, err := Create(host, now)
	if err != nil {
		t.Fatal(err)
	}
	if err := Verify(data, host, now); err != nil {
		t.Fatal(err)
	}
	cert := leaf(t, data)
	key, ok := cert.PublicKey.(*ecdsa.PublicKey)
	if !ok || key.Curve != elliptic.P256() {
		t.Fatalf("want a P-256 key, got %T", cert.PublicKey)
	}
	if cert.Subject.CommonName != "DeskHelm" || cert.IsCA || !cert.BasicConstraintsValid ||
		cert.KeyUsage != x509.KeyUsageDigitalSignature ||
		len(cert.ExtKeyUsage) != 1 || cert.ExtKeyUsage[0] != x509.ExtKeyUsageServerAuth ||
		len(cert.IPAddresses) != 1 || cert.IPAddresses[0].String() != host || len(cert.DNSNames) != 0 {
		t.Fatalf("unexpected certificate: %+v", cert)
	}
	if days := cert.NotAfter.Sub(now).Hours() / 24; days < 3649 || days > 3651 {
		t.Fatalf("want 3650 days, got %v", days)
	}
	// The same bytes must load as a server identity: certificate, then its key.
	if _, err := tls.X509KeyPair(data, data); err != nil {
		t.Fatal(err)
	}
}

func TestVerifyRefusesOtherCertificates(t *testing.T) {
	now := time.Now()
	data, err := Create(host, now)
	if err != nil {
		t.Fatal(err)
	}
	other, _ := Create("10.0.0.1", now)
	tampered := bytes.Replace(data, []byte("\n"), []byte("\nAA"), 2)
	for name, test := range map[string]struct {
		data []byte
		host string
		at   time.Time
	}{
		"another address": {data, "192.168.7.10", now},
		"a name":          {data, "localhost", now},
		"expired":         {data, host, now.Add(3651 * 24 * time.Hour)},
		"not yet valid":   {data, host, now.Add(-time.Hour)},
		"not a pem":       {[]byte("hello"), host, now},
		"tampered":        {tampered, host, now},
		"key first":       {data[bytes.Index(data, []byte("-----BEGIN PRIVATE")):], host, now},
		"other identity":  {other, host, now},
	} {
		if Verify(test.data, test.host, test.at) == nil {
			t.Errorf("%s: accepted", name)
		}
	}
	if _, err := Create("example.com", now); err == nil {
		t.Error("a name was accepted as a host")
	}
}

// The Linux service uses openssl. Each side must accept the other's identity.
func TestAgreesWithOpenssl(t *testing.T) {
	openssl, err := exec.LookPath("openssl")
	if err != nil {
		t.Skip("no openssl command")
	}
	directory := t.TempDir()
	run := func(arguments ...string) error {
		return exec.Command(openssl, arguments...).Run()
	}
	verify := func(file, address string) error {
		return run("verify", "-CAfile", file, "-check_ss_sig", "-verify_ip", address, "-purpose", "sslserver", file)
	}
	ours := filepath.Join(directory, "ours.pem")
	data, err := Create(host, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(ours, data, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := verify(ours, host); err != nil {
		t.Fatalf("openssl refused our identity: %v", err)
	}
	if verify(ours, "192.168.7.10") == nil {
		t.Fatal("openssl accepted another address")
	}

	cert, key := filepath.Join(directory, "cert.pem"), filepath.Join(directory, "key.pem")
	if err := run("req", "-config", os.DevNull, "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
		"-nodes", "-days", "3650", "-subj", "/CN=DeskHelm", "-out", cert, "-keyout", key,
		"-addext", "subjectAltName=IP:"+host, "-addext", "basicConstraints=critical,CA:FALSE",
		"-addext", "keyUsage=critical,digitalSignature", "-addext", "extendedKeyUsage=serverAuth"); err != nil {
		t.Fatal(err)
	}
	theirs, err := os.ReadFile(cert)
	if err != nil {
		t.Fatal(err)
	}
	if err := Verify(theirs, host, time.Now()); err != nil {
		t.Fatalf("we refused openssl's identity: %v", err)
	}
	a, b := leaf(t, data), leaf(t, theirs)
	if a.KeyUsage != b.KeyUsage || a.IsCA != b.IsCA || a.Subject.String() != b.Subject.String() ||
		a.SignatureAlgorithm != b.SignatureAlgorithm || a.Version != b.Version {
		t.Fatalf("the two identities differ: %+v\n%+v", a, b)
	}
}
