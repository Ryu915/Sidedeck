"""HTTPS for the phone, with certificates Sidedeck makes for itself.

Over plain HTTP, anyone on the same Wi-Fi could read the pairing token, your
messages and your clipboard. HTTPS encrypts all of it, and it also lets the
phone's browser keep its screen on properly (the Wake Lock API).

Real certificates come from a public authority and need a public domain name,
which a Mac on home Wi-Fi doesn't have. So Sidedeck is its own small authority:
  - the authority ("Sidedeck on <your Mac>") is made once and kept for 10 years
  - it signs a certificate for this Mac's Wi-Fi address and network name, which
    is made again whenever the address changes, and every year
Install the authority on the phone once and the browser trusts Sidedeck fully.
Without it, the browser warns once, and you can choose to go on.

An authority on your phone could, in principle, vouch for any website. So this
one carries a name constraint, which browsers enforce: it's only good for
private network addresses and .local names, and never for a real website,
even if someone copied its key.

The keys stay in ~/Library/Application Support/Sidedeck/tls, readable only by you.
"""

import datetime
import ipaddress
from pathlib import Path

from config import DATA

FOLDER = DATA / "tls"
AUTHORITY_YEARS = 10
CERTIFICATE_DAYS = 397  # browsers refuse certificates that last longer than this
RENEW_DAYS = 30  # make a new one when this close to running out


def _permitted():
    """Where the authority may vouch: home networks and this Mac, nowhere on the internet."""
    from cryptography import x509

    networks = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16"]
    return ([x509.IPAddress(ipaddress.ip_network(n)) for n in networks]
            + [x509.DNSName("local"), x509.DNSName("localhost")])


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_bytes(data)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


class Certificates:
    def __init__(self, folder: Path | None = None, mac_name: str = "this Mac") -> None:
        folder = folder or FOLDER
        self.folder = folder
        self.mac_name = mac_name
        self.authority_cert = folder / "authority.crt"
        self.authority_key = folder / "authority.key"
        self.cert = folder / "sidedeck.crt"  # this Mac's certificate, then the authority's
        self.key = folder / "sidedeck.key"

    def ready(self, addresses: list[str], names: list[str]) -> tuple[Path, Path]:
        """Make sure there's a valid certificate for these addresses and names. Returns (cert, key)."""
        if not self.authority_cert.exists() or not self.authority_key.exists():
            self._make_authority()
        if not self._still_good(addresses, names):
            self._make_certificate(addresses, names)
        return self.cert, self.key

    def authority_pem(self) -> bytes:
        """The authority's certificate, which is public, for installing on the phone."""
        return self.authority_cert.read_bytes()

    def _make_authority(self) -> None:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Sidedeck on {self.mac_name}"[:64])])
        now = _now()
        cert = (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365 * AUTHORITY_YEARS))
            # path_length=0: it can sign certificates, but nothing it signs can sign anything.
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.NameConstraints(permitted_subtrees=_permitted(), excluded_subtrees=None), critical=True)
            .sign(key, hashes.SHA256())
        )
        _write_private(self.authority_key, key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.authority_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        self.cert.unlink(missing_ok=True)  # signed by the old authority, if there was one

    def _still_good(self, addresses: list[str], names: list[str]) -> bool:
        from cryptography import x509

        try:
            cert = x509.load_pem_x509_certificate(self.cert.read_bytes())
            authority = x509.load_pem_x509_certificate(self.authority_cert.read_bytes())
        except (OSError, ValueError):
            return False
        if not self.key.exists() or cert.issuer != authority.subject:
            return False
        if cert.not_valid_after_utc - _now() < datetime.timedelta(days=RENEW_DAYS):
            return False
        covered = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have_ips = {str(ip) for ip in covered.get_values_for_type(x509.IPAddress)}
        have_names = set(covered.get_values_for_type(x509.DNSName))
        return set(addresses) <= have_ips and set(names) <= have_names

    def _make_certificate(self, addresses: list[str], names: list[str]) -> None:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

        authority = x509.load_pem_x509_certificate(self.authority_cert.read_bytes())
        authority_key = serialization.load_pem_private_key(self.authority_key.read_bytes(), password=None)
        key = ec.generate_private_key(ec.SECP256R1())
        now = _now()
        all_ips = sorted(set(addresses) | {"127.0.0.1"})
        all_names = sorted(set(names) | {"localhost"})
        cert = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, all_names[0][:64])]))
            .issuer_name(authority.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=CERTIFICATE_DAYS))
            # Browsers only look here for the names a certificate is good for.
            .add_extension(x509.SubjectAlternativeName(
                [x509.DNSName(n) for n in all_names] + [x509.IPAddress(ipaddress.ip_address(a)) for a in all_ips]),
                critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.public_key()), critical=False)
            .sign(authority_key, hashes.SHA256())
        )
        _write_private(self.key, key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        # The authority goes after this Mac's certificate, so the phone gets the whole chain.
        self.cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + self.authority_pem())
