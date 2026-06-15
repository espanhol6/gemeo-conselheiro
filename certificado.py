"""
certificado.py — Certificado HTTPS autoassinado para o modo chamada.

Porquê isto: o browser do telemóvel só dá acesso ao microfone em páginas
HTTPS. Como o servidor corre no teu portátil (rede local), geramos um
certificado próprio. Na primeira visita o telemóvel mostra um aviso de
segurança — é normal (o certificado é teu, não de uma autoridade) e basta
aceitar uma vez.
"""

import datetime
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def garantir_certificado(pasta: Path, ip: str) -> tuple[Path, Path]:
    """
    Garante que existe um certificado em <pasta>; cria-o se for preciso.
    Devolve (caminho_certificado, caminho_chave).
    """
    pasta.mkdir(exist_ok=True)
    caminho_cert = pasta / "gemeo.crt"
    caminho_chave = pasta / "gemeo.key"

    if caminho_cert.exists() and caminho_chave.exists():
        return caminho_cert, caminho_chave

    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Gemeo Conselheiro")])
    nomes_alternativos = x509.SubjectAlternativeName([
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        x509.IPAddress(ipaddress.ip_address(ip)),
    ])

    agora = datetime.datetime.now(datetime.timezone.utc)
    certificado = (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)  # autoassinado: o emissor somos nós próprios
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - datetime.timedelta(days=1))
        .not_valid_after(agora + datetime.timedelta(days=3650))
        .add_extension(nomes_alternativos, critical=False)
        .sign(chave, hashes.SHA256())
    )

    caminho_chave.write_bytes(
        chave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    caminho_cert.write_bytes(certificado.public_bytes(serialization.Encoding.PEM))

    return caminho_cert, caminho_chave
