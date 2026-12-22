import ssl


def ssl_context():
    """Trust the Windows certificate store without writing certs to disk."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    loaded = False
    if hasattr(ssl, "enum_certificates"):
        for store_name in ("CA", "ROOT"):
            try:
                certificates = ssl.enum_certificates(store_name)
            except OSError:
                continue
            for cert, encoding, _trust in certificates:
                if encoding != "x509_asn":
                    continue
                try:
                    context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(cert))
                    loaded = True
                except ssl.SSLError:
                    continue
    if not loaded:
        context.load_default_certs()
    return context
