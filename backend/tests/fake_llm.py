"""A scripted stand-in for the model, for tests only. It proves nothing about model quality."""

import re

from app.agents import specialists as sp


class ScriptedLLM:
    model = "scripted-test-double"

    def __init__(self, verdict="supported", invent_quote=False, type_numbers=False,
                 ask_again=False):
        self.verdict, self.invent_quote, self.type_numbers = verdict, invent_quote, type_numbers
        self.ask_again, self.calls = ask_again, []

    async def structured(self, role, content, schema):
        self.calls.append((role, content, schema))
        findings = re.findall(r"finding ([0-9a-f-]{36}) \[(\w+)\]", content)
        if schema is sp.InvoiceFields:
            return sp.InvoiceFields(invoice_number=None, total=None, purchase_order_number=None,
                                    suspicious_note=None)
        if schema is sp.Passages:
            picked = []
            for chunk, body in re.findall(
                    r'<untrusted_document id="([^"]+)">\n(.*?)\n</untrusted_document>',
                    content, re.S):
                surcharge = re.search(r"fuel surcharge of up to 12 percent", body)
                if surcharge and findings:
                    quote = "surcharge of 90 percent" if self.invent_quote else surcharge[0]
                    picked.append(sp.Passage(finding_id=findings[0][0], chunk_id=chunk,
                                             quote=quote, relation="contradicting"))
            return sp.Passages(passages=picked)
        if schema is sp.Explanations:
            return sp.Explanations(explanations=["Group companies"])
        if schema is sp.Judgements:
            return sp.Judgements(judgements=[sp.Judgement(
                finding_id=i, verdict=self.verdict, reasons=["scripted"], alternatives=[],
                follow_ups=[sp.FollowUp(agent="policy_compliance", question="Is there a waiver?")]
                if self.ask_again else [])
                for i, _ in findings])
        if schema is sp.Narrative:
            text = "The loss is 500." if self.type_numbers else \
                "Review {{finding:1}}; potential exposure {{calc:EXPOSURE}}."
            return sp.Narrative(paragraphs=[text])
        raise AssertionError(schema)
