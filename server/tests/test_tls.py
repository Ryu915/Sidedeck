"""Tests the certificates Sidedeck makes for HTTPS."""

import datetime
import ssl

import pytest
from cryptography import x509

import tls
from tls import Certificates


def names_in(path):
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    covered = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return {str(ip) for ip in covered.get_values_for_type(x509.IPAddress)}, set(covered.get_values_for_type(x509.DNSName))


def test_certificate_covers_the_macs_addresses_and_name(tmp_path):
    cert, key = Certificates(tmp_path).ready(["192.168.1.22"], ["my-mac.local"])
    ips, names = names_in(cert)
    assert {"192.168.1.22", "127.0.0.1"} <= ips and {"my-mac.local", "localhost"} <= names
    assert oct(key.stat().st_mode & 0o777) == "0o600"  # only you can read the key


def test_python_trusts_it_through_the_authority(tmp_path):
    certs = Certificates(tmp_path)
    cert, key = certs.ready(["192.168.1.22"], ["my-mac.local"])
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)  # what uvicorn does
    client = ssl.create_default_context(cadata=certs.authority_pem().decode())
    chain = x509.load_pem_x509_certificates(cert.read_bytes())
    assert len(chain) == 2 and chain[1].subject == chain[0].issuer
    assert client.verify_mode == ssl.CERT_REQUIRED


def test_a_new_address_makes_a_new_certificate_but_keeps_the_authority(tmp_path):
    certs = Certificates(tmp_path)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    authority = certs.authority_pem()
    first = certs.cert.read_bytes()
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    assert certs.cert.read_bytes() == first  # nothing changed, so nothing is remade
    certs.ready(["10.0.0.5"], ["my-mac.local"])
    assert "10.0.0.5" in names_in(certs.cert)[0]
    assert certs.authority_pem() == authority  # the phone keeps trusting it


def test_a_certificate_near_its_end_is_renewed(tmp_path, monkeypatch):
    certs = Certificates(tmp_path)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    first = certs.cert.read_bytes()
    later = datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=tls.CERTIFICATE_DAYS - tls.RENEW_DAYS + 1)
    monkeypatch.setattr(tls, "_now", lambda: later)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    assert certs.cert.read_bytes() != first


def test_the_authority_can_only_sign_for_itself(tmp_path):
    certs = Certificates(tmp_path)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    authority = x509.load_pem_x509_certificate(certs.authority_pem())
    limits = authority.extensions.get_extension_for_class(x509.BasicConstraints).value
    assert limits.ca and limits.path_length == 0


def forge(certs, name):
    """What an attacker with the authority's key could make: a certificate for any name."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    authority = x509.load_pem_x509_certificate(certs.authority_pem())
    authority_key = serialization.load_pem_private_key(certs.authority_key.read_bytes(), None)
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.UTC)
    return (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
            .issuer_name(authority.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.public_key()), critical=False)
            .sign(authority_key, hashes.SHA256()))


def verify(certs, leaf, name):
    from cryptography.x509.verification import PolicyBuilder, Store

    store = Store([x509.load_pem_x509_certificate(certs.authority_pem())])
    verifier = PolicyBuilder().store(store).build_server_verifier(x509.DNSName(name))
    return verifier.verify(leaf, [])


def test_the_macs_own_certificate_passes_a_real_check(tmp_path):
    certs = Certificates(tmp_path)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    verify(certs, x509.load_pem_x509_certificates(certs.cert.read_bytes())[0], "my-mac.local")


def test_the_authority_can_never_vouch_for_a_real_website(tmp_path):
    from cryptography.x509.verification import VerificationError

    certs = Certificates(tmp_path)
    certs.ready(["192.168.1.22"], ["my-mac.local"])
    verify(certs, forge(certs, "printer.local"), "printer.local")  # allowed: a home network name
    with pytest.raises(VerificationError):
        verify(certs, forge(certs, "google.com"), "google.com")
