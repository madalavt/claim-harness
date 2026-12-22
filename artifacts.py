"""A local PDF artifact tool for the managed agent; no model-generated file transfers."""
from __future__ import annotations

import io
import os
import re
import uuid
from pathlib import Path

import httpx
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

# Deliberately narrow POC source allowlist: no arbitrary URLs, redirects or local file reads.
PDF_SOURCE = 'https://www.tdi.texas.gov/forms/dwc/dwc001rpt.pdf'
MAX_PDF_BYTES = 10 * 1024 * 1024
SENSITIVE_FIELD = re.compile(r'social\s*security|\bssn\b|date\s*of\s*birth|\bdob\b|signature|certif', re.I)


def download_pdf(url):
    parts, length = [], 0
    try:
        with httpx.stream('GET', url, timeout=30, follow_redirects=False) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                length += len(chunk)
                if length > MAX_PDF_BYTES:
                    raise ValueError('PDF exceeds the 10 MiB artifact limit.')
                parts.append(chunk)
    except httpx.HTTPError as error:
        raise ValueError('Could not download the approved PDF template; try again later.') from error
    return b''.join(parts)


def fill_pdf(args, data_dir, session_id):
    """Inspect fields, or fill a NEW interactive copy and independently verify its saved values."""
    if not isinstance(args, dict) or args.get('source_url') != PDF_SOURCE:
        raise ValueError('This POC PDF tool supports only the approved Texas DWC001 PDF URL.')
    values = args.get('fields', {})
    if not isinstance(values, dict) or len(values) > 100 or any(
            not isinstance(k, str) or not isinstance(v, str) or len(v) > 6000 for k, v in values.items()):
        raise ValueError('Provide at most 100 exact field names mapped to string values.')
    payload = download_pdf(PDF_SOURCE)
    try:
        # The public template has malformed padding in an encrypted stream. Use pypdf
        # compatibility mode; saved values and untouched fields are still checked below.
        reader = PdfReader(io.BytesIO(payload), strict=False)
        if reader.is_encrypted and not reader.decrypt(''):
            raise ValueError('Template requires a password.')
        fields = reader.get_fields() or {}
    except Exception as error:
        raise ValueError('The approved template is not a readable PDF.') from error
    if not values:
        return {'source_url':PDF_SOURCE, 'fields':[
            {'name':name, 'label':str(field.get('/TU', name)), 'type':str(field.get('/FT', '')),
             'blocked':bool(SENSITIVE_FIELD.search(name+' '+str(field.get('/TU', ''))) or field.get('/FT') == '/Sig'),
             'choices':[str(v) for v in field.get('/_States_', [])]}
            for name, field in fields.items()]}
    for name, value in values.items():
        if name not in fields:
            raise ValueError('Unknown PDF field. Inspect exact field names first.')
        field = fields[name]
        if SENSITIVE_FIELD.search(name+' '+str(field.get('/TU', ''))) or field.get('/FT') == '/Sig':
            raise ValueError('Sensitive, signature and certification fields must be completed by the human.')
        if field.get('/FT') not in ('/Tx', '/Btn', '/Ch'):
            raise ValueError('This PDF field type is not supported.')
        if field.get('/MaxLen') and len(value) > field['/MaxLen']:
            raise ValueError('A value exceeds the PDF field length limit.')
        if field.get('/FT') == '/Btn' and value not in [str(v) for v in field.get('/_States_', [])]:
            raise ValueError('Use an exact checkbox export value from the inspected choices.')
    writer = PdfWriter(clone_from=reader)
    form = writer._root_object['/AcroForm']
    # Verified workaround for managed Chromium's unembedded Helvetica form-text rendering.
    for owner in [form, *[f.get_object() for f in form['/Fields']]]:
        fonts = owner.get('/DR', {}).get('/Font', {})
        for font in fonts.values():
            font = font.get_object()
            if font.get('/BaseFont') == '/Helvetica':
                font[NameObject('/BaseFont')] = NameObject('/Courier')
    for page in writer.pages:
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
    output = io.BytesIO()
    writer.write(output)
    payload = output.getvalue()
    verified = PdfReader(io.BytesIO(payload))
    saved = verified.get_fields() or {}
    if set(saved) != set(fields) or len(verified.pages) != len(reader.pages):
        raise ValueError('PDF verification failed: pages or form fields changed.')
    if any(str(saved[name].get('/V', '')) != value for name, value in values.items()):
        raise ValueError('PDF verification failed: saved values do not match the requested fields.')
    if any(saved[name].get('/V') != field.get('/V') for name, field in fields.items() if name not in values):
        raise ValueError('PDF verification failed: an unrequested field changed.')
    directory = Path(data_dir) / 'artifacts' / session_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    filename = uuid.uuid4().hex + '.pdf'
    target = directory / filename
    with target.open('xb') as handle:
        os.chmod(target, 0o600)
        handle.write(payload)
    return {'url':f'/api/sessions/{session_id}/artifacts/{filename}', 'pages':len(verified.pages),
            'filled_fields':sum(f.get('/V') not in (None, '', '/Off') for f in saved.values()),
            'verified_fields':list(values), 'bytes':len(payload)}
