`dwc001-original.pdf` is the blank public Texas DWC001 template downloaded from
https://www.tdi.texas.gov/forms/dwc/dwc001rpt.pdf on 2026-10-17.

It contains no customer data. Keep the original bytes: its malformed encrypted-stream padding
reproduces the strict-parser failure that blocked the real PDF draft workflow. The regression test
uses compatibility mode and verifies saved values plus all untouched fields.
