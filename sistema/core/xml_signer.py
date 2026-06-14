"""XML digital signature for Brazilian NF-e events (V8.6).

Uses lxml and cryptography (both already in requirements.txt).
Algorithm: RSA-SHA1, inclusive C14N (http://www.w3.org/TR/2001/REC-xml-c14n-20010315).
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

_NS_DS = "http://www.w3.org/2000/09/xmldsig#"
_NS_NFE = "http://www.portalfiscal.inf.br/nfe"

_C14N_ALG = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
_RSA_SHA1_ALG = "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
_SHA1_ALG = "http://www.w3.org/2000/09/xmldsig#sha1"
_ENVELOPED_ALG = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"


def _c14n_bytes(element: etree._Element) -> bytes:
    """Return inclusive C14N serialization of element (no comments)."""
    return etree.tostring(element, method="c14n", exclusive=False, with_comments=False)


def sign_nfe_evento(env_evento_xml: str, cert_pem: bytes, private_key_pem: bytes) -> str:
    """Sign an envEvento XML string with RSA-SHA1 (inclusive C14N).

    Steps:
    1. Parse the envEvento XML.
    2. Find infEvento element with its Id attribute.
    3. Compute inclusive C14N of infEvento → SHA-1 digest (DigestValue).
    4. Build SignedInfo XML → C14N it → sign with RSA-SHA1 (SignatureValue).
    5. Build Signature element and append inside the evento element (after infEvento).
    6. Return signed XML as string.

    Args:
        env_evento_xml: the envEvento XML string (unsigned).
        cert_pem: PEM-encoded certificate bytes.
        private_key_pem: PEM-encoded RSA private key bytes.

    Returns:
        Signed envEvento XML string.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)
    root = etree.fromstring(env_evento_xml.encode("utf-8") if isinstance(env_evento_xml, str) else env_evento_xml, parser=parser)

    # Find infEvento element
    inf_evento_nodes = root.xpath("//*[local-name()='infEvento']")
    if not inf_evento_nodes:
        raise ValueError("Element infEvento not found in envEvento XML.")
    inf_evento = inf_evento_nodes[0]

    inf_id = inf_evento.get("Id", "")
    if not inf_id:
        raise ValueError("infEvento element has no Id attribute.")

    # Step 3: C14N of infEvento → SHA-1 digest
    inf_c14n = _c14n_bytes(inf_evento)
    digest_bytes = hashlib.sha1(inf_c14n).digest()
    digest_value = base64.b64encode(digest_bytes).decode("ascii")

    # Step 4a: Build SignedInfo as string (with namespace declarations needed for C14N)
    signed_info_xml = (
        f'<SignedInfo xmlns="{_NS_DS}">'
        f'<CanonicalizationMethod Algorithm="{_C14N_ALG}"/>'
        f'<SignatureMethod Algorithm="{_RSA_SHA1_ALG}"/>'
        f'<Reference URI="#{inf_id}">'
        f'<Transforms>'
        f'<Transform Algorithm="{_ENVELOPED_ALG}"/>'
        f'<Transform Algorithm="{_C14N_ALG}"/>'
        f'</Transforms>'
        f'<DigestMethod Algorithm="{_SHA1_ALG}"/>'
        f'<DigestValue>{digest_value}</DigestValue>'
        f'</Reference>'
        f'</SignedInfo>'
    )

    # Step 4b: C14N of SignedInfo → sign with RSA-SHA1
    si_elem = etree.fromstring(signed_info_xml.encode("utf-8"), parser=parser)
    si_c14n = _c14n_bytes(si_elem)

    private_key = serialization.load_pem_private_key(private_key_pem, password=None)
    sig_bytes = private_key.sign(si_c14n, padding.PKCS1v15(), hashes.SHA1())
    signature_value = base64.b64encode(sig_bytes).decode("ascii")

    # Extract X509Certificate (strip PEM headers)
    cert_b64 = _extract_cert_b64(cert_pem)

    # Step 5: Build Signature element
    sig_xml = (
        f'<Signature xmlns="{_NS_DS}">'
        f'{signed_info_xml}'
        f'<SignatureValue>{signature_value}</SignatureValue>'
        f'<KeyInfo>'
        f'<X509Data>'
        f'<X509Certificate>{cert_b64}</X509Certificate>'
        f'</X509Data>'
        f'</KeyInfo>'
        f'</Signature>'
    )
    sig_elem = etree.fromstring(sig_xml.encode("utf-8"), parser=parser)

    # Step 5b: Append Signature inside evento element (after infEvento)
    evento_nodes = root.xpath("//*[local-name()='evento']")
    if not evento_nodes:
        raise ValueError("Element evento not found in envEvento XML.")
    evento_elem = evento_nodes[0]
    evento_elem.append(sig_elem)

    # Step 6: Return serialized XML
    return etree.tostring(root, encoding="unicode", xml_declaration=False)


def _extract_cert_b64(cert_pem: bytes) -> str:
    """Extract base64 content from PEM certificate (strip header/footer/newlines)."""
    lines = cert_pem.decode("utf-8", errors="ignore").splitlines()
    b64_lines = [ln for ln in lines if ln and not ln.startswith("-----")]
    return "".join(b64_lines)
