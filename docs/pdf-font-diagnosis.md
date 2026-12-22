# Managed browser PDF text-entry diagnosis

Verified 2026-10-17 in us-east-1, using a disposable AgentCore Browser session and native `InvokeBrowser` mouse/keyboard/screenshot actions. No submissions or sensitive fields were entered. Production Harness configuration was unchanged.

## Reproduction and controls

Enter `Avery 123` into the first text field, then Tab to commit the value.

| PDF / renderer | Result |
| --- | --- |
| Original Texas DWC001 PDF in managed Chromium | Letters are square glyphs; digits readable |
| Reserialized DWC001, still Helvetica | Same failure |
| DWC001 with only form Helvetica font references changed to Courier | All text readable |
| DWC001 with page 3's space-only Arial subset removed, Helvetica retained | Same failure; subset collision hypothesis rejected |
| Minimal new one-page PDF, one Helvetica text field, no embedded fonts | Same failure; Texas-specific document corruption rejected |
| DWC001 populated with pypdf and rendered independently with Poppler | Text readable |
| Earlier manual Live View keyboard entry | Same square glyphs as native automation |

The minimal PDF is the useful regression fixture: native typing `Avery 123` must visibly render those exact characters, both while editing and after Tab. A successful API response alone does not pass this test.

## Finding

This is a managed Chromium/PDFium font substitution/rendering failure for unembedded Helvetica in editable form fields. It is outside the React conversation UI and DCV transport. The precise internal font-selection bug is not proven; the available tests do **not** establish which installed font or PDFium implementation branch is responsible. This browser is AWS managed, so changing the local Mac's fonts cannot repair it.

The source form's `/Helv` resources use unembedded `/Helvetica`. Standard static document labels render normally because their font resources differ. Chromium's source explicitly maps Helvetica to Arial for Linux PDF font substitution: https://chromium.googlesource.com/chromium/src/+/HEAD/pdf/pdfium/pdfium_font_helpers.cc . This explains why substitution is relevant; it does not by itself identify the failing AWS font.

## Verified workaround and limits

`output/pdf/dwc001-browser-test/dwc001-browser-compatible.pdf` is a **blank derivative**, with only the AcroForm and field-local `/Helv` BaseFont values changed from Helvetica to Courier. Fields remain interactive and all three pages are retained. The original downloaded PDF is unchanged. This diagnostic derivative was serialized without the original PDF's encryption/permission wrapper; it is not a security-preserving production transformation and must not be silently applied to user documents.

`font-workaround-verified.png` is an actual native cloud browser screenshot of keyboard entry in that derivative, not an offline PDF rendering. It demonstrates the font workaround, not completion of the entire CSV task. No SSN, DOB or signature was entered.

A production solution should use a controlled PDF artifact viewer with explicit font resources, or have AWS correct the managed browser font environment. Opening the original public URL in the existing browser still reproduces the defect. Do not claim the original URL is fixed and do not retry form typing indefinitely.

Diagnostic assets and logs are in `.data/pdf-browser-test/` (ignored). Test cloud sessions are stopped after verification. No account-wide browser settings or other user sessions were modified.

## Application workflow update, 2026-10-19

The managed agent now has a `fill_pdf_form` inline tool backed by the local app's PDF artifact service
for the exact approved Texas template URL. It fills a new draft, applies the verified Courier workaround,
checks saved field values and all untouched fields, and returns a real conversation download. It does
not type into the native cloud browser's PDF viewer. That original remains unchanged.

The real source also has malformed padding in an encrypted stream: pypdf strict mode decrypts the
file but fails while reading its fields. The original public blank PDF is now a regression fixture;
compatibility mode reads all 99 fields, and the tool independently verifies the rewritten draft.
