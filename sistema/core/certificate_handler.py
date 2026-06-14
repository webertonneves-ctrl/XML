from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, pkcs12


@dataclass(slots=True)
class CertificateData:
    private_key_pem: bytes
    cert_pem: bytes
    cert_obj: x509.Certificate
    cnpj: str | None


class CertificateHandler:
    @staticmethod
    def load_pfx(pfx_path: str, password: str) -> CertificateData:
        data = Path(pfx_path).read_bytes()
        private_key, cert, _ = pkcs12.load_key_and_certificates(data, password.encode("utf-8"))
        if not private_key or not cert:
            raise ValueError("PFX inválido: chave privada ou certificado ausente")

        now = datetime.now(timezone.utc)
        if cert.not_valid_after_utc < now:
            raise ValueError("Certificado expirado")

        cert_pem = cert.public_bytes(Encoding.PEM)
        key_pem = private_key.private_bytes(
            encoding=Encoding.PEM,
            format=PrivateFormat.PKCS8,
            encryption_algorithm=NoEncryption(),
        )
        cnpj = CertificateHandler.extract_cnpj_from_subject(cert)
        return CertificateData(private_key_pem=key_pem, cert_pem=cert_pem, cert_obj=cert, cnpj=cnpj)

    @staticmethod
    def extract_cnpj_from_subject(cert: x509.Certificate) -> str | None:
        subject = cert.subject.rfc4514_string()
        match = re.search(r"2\.16\.76\.1\.3\.3=([0-9]{14})", subject)
        return match.group(1) if match else None
