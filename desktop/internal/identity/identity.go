// Package identity makes and checks the LAN listener's TLS identity where no
// openssl command exists (ADR 0079). It matches what the Linux service asks
// of openssl, so a paired phone sees the same kind of pinned leaf.
package identity

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"math/big"
	"net"
	"time"
)

// Limit bounds a certificate read from the caller.
const Limit = 16 * 1024

const lifetime = 3650 * 24 * time.Hour

func address(host string) (net.IP, error) {
	ip := net.ParseIP(host).To4()
	if ip == nil || ip.String() != host {
		return nil, errors.New("the host must be a canonical IPv4 address")
	}
	return ip, nil
}

// Create returns a self-signed P-256 leaf for host followed by its key, both PEM.
func Create(host string, now time.Time) ([]byte, error) {
	ip, err := address(host)
	if err != nil {
		return nil, err
	}
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	serial, err := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 159))
	if err != nil {
		return nil, err
	}
	template := &x509.Certificate{
		SerialNumber:          serial,
		Subject:               pkix.Name{CommonName: "DeskHelm"},
		NotBefore:             now.Add(-time.Minute),
		NotAfter:              now.Add(lifetime),
		KeyUsage:              x509.KeyUsageDigitalSignature,
		ExtKeyUsage:           []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		BasicConstraintsValid: true,
		IPAddresses:           []net.IP{ip},
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if err != nil {
		return nil, err
	}
	private, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		return nil, err
	}
	var out bytes.Buffer
	if err := pem.Encode(&out, &pem.Block{Type: "CERTIFICATE", Bytes: der}); err != nil {
		return nil, err
	}
	if err := pem.Encode(&out, &pem.Block{Type: "PRIVATE KEY", Bytes: private}); err != nil {
		return nil, err
	}
	return out.Bytes(), nil
}

// Verify checks the first certificate in data as openssl does for
// "verify -CAfile self -check_ss_sig -verify_ip host -purpose sslserver",
// and also refuses a certificate authority.
func Verify(data []byte, host string, now time.Time) error {
	ip, err := address(host)
	if err != nil {
		return err
	}
	block, _ := pem.Decode(data)
	if block == nil || block.Type != "CERTIFICATE" {
		return errors.New("no certificate")
	}
	cert, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return errors.New("the certificate is malformed")
	}
	if !bytes.Equal(cert.RawIssuer, cert.RawSubject) {
		return errors.New("the certificate is not self-signed")
	}
	if cert.CheckSignature(cert.SignatureAlgorithm, cert.RawTBSCertificate, cert.Signature) != nil {
		return errors.New("the certificate's signature is invalid")
	}
	if now.Before(cert.NotBefore) || now.After(cert.NotAfter) {
		return errors.New("the certificate is not valid now")
	}
	if cert.IsCA {
		return errors.New("the certificate is an authority")
	}
	named := false
	for _, candidate := range cert.IPAddresses {
		named = named || candidate.Equal(ip)
	}
	if !named {
		return errors.New("the certificate does not name this address")
	}
	const serverUses = x509.KeyUsageDigitalSignature | x509.KeyUsageKeyEncipherment | x509.KeyUsageKeyAgreement
	if cert.KeyUsage != 0 && cert.KeyUsage&serverUses == 0 {
		return errors.New("the certificate cannot serve TLS")
	}
	serves := len(cert.ExtKeyUsage) == 0 && len(cert.UnknownExtKeyUsage) == 0
	for _, usage := range cert.ExtKeyUsage {
		serves = serves || usage == x509.ExtKeyUsageServerAuth
	}
	if !serves {
		return errors.New("the certificate cannot serve TLS")
	}
	return nil
}
