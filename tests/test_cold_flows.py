"""Tests for cold-start end-to-end static flow tracing (Route -> Helper -> DB, Supplier & Auth)."""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "ontology-extraction/scripts"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SCRIPTS))

import agent_tools as at  # noqa: E402
import cold_flows  # noqa: E402
import ontologyex.cli as cli  # noqa: E402


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class ColdFlowsPythonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ontologyex-flows-py-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _write(
            self.tmp,
            {
                "pyproject.toml": '[project]\nname = "demo-pay"\nversion = "0.1.0"\ndependencies = ["fastapi", "stripe", "sendgrid"]\n',
                "app/__init__.py": "",
                "app/models.py": (
                    "from sqlmodel import SQLModel, Field\n\n"
                    "class User(SQLModel, table=True):\n"
                    "    id: int | None = Field(default=None, primary_key=True)\n\n"
                    "class Payment(SQLModel, table=True):\n"
                    "    id: int | None = Field(default=None, primary_key=True)\n\n"
                    "class Refund(SQLModel, table=True):\n"
                    "    id: int | None = Field(default=None, primary_key=True)\n"
                ),
                "app/crud.py": (
                    "from sqlmodel import select\n"
                    "from app.models import Payment, Refund\n\n"
                    "def load_payment(session, payment_id: int):\n"
                    "    return session.exec(select(Payment)).first()\n\n"
                    "def save_refund(session, amount: int):\n"
                    "    row = Refund(id=amount)\n"
                    "    session.add(row)\n"
                    "    session.commit()\n"
                    "    return row\n"
                ),
                "app/services/billing.py": (
                    "import stripe\n"
                    "import sendgrid\n"
                    "from app import crud\n\n"
                    "def execute_refund(session, payment_id: int, amount: int):\n"
                    "    existing = crud.load_payment(session, payment_id)\n"
                    "    charge = stripe.Refund.create(payment_intent='pi_123', amount=amount)\n"
                    "    saved = crud.save_refund(session, amount)\n"
                    "    sendgrid.send_receipt(saved)\n"
                    "    return charge\n"
                ),
                "app/api/routes.py": (
                    "import stripe\n"
                    "from fastapi import APIRouter, Depends\n"
                    "from app.models import Payment\n"
                    "from app.services.billing import execute_refund\n\n"
                    "router = APIRouter(prefix='/api/v1')\n\n"
                    "@router.post('/refunds')\n"
                    "def issue_refund(session, current_user: CurrentUser):\n"
                    "    return execute_refund(session, 1, 500)\n\n"
                    "@router.post('/webhooks/stripe')\n"
                    "def stripe_webhook(payload: bytes, sig: str, session):\n"
                    "    event = stripe.Webhook.construct_event(payload, sig, 'whsec_test')\n"
                    "    session.add(Payment(id=2))\n"
                    "    return event\n\n"
                    "@router.post('/webhooks/unsigned')\n"
                    "def unsigned_webhook(session):\n"
                    "    session.add(Payment(id=3))\n"
                    "    return {'ok': True}\n\n"
                    "@router.delete('/payments/{payment_id}')\n"
                    "def purge_payment(payment_id: int, session):\n"
                    "    row = Payment(id=payment_id)\n"
                    "    session.delete(row)\n"
                    "    return {'deleted': payment_id}\n\n"
                    "@router.post('/login/access-token')\n"
                    "def login_token(session):\n"
                    "    session.add(Payment(id=99))\n"
                    "    return {'token': 'x'}\n"
                ),
            },
        )

    def test_traces_three_hop_fastapi_flows_and_findings(self) -> None:
        report = cold_flows.analyze(self.tmp)
        self.assertFalse(report["execution_authorized"])
        self.assertEqual(report["kind"], "COLD_START_CODE_FLOWS")
        by_label = {fl["label"]: fl for fl in report["flows"]}

        refund = by_label["POST /api/v1/refunds"]
        self.assertEqual([h["symbol"] for h in refund["call_chain"]], ["execute_refund", "load_payment", "save_refund"])
        self.assertEqual({r["table"] for r in refund["tables_read"]}, {"Payment"})
        self.assertEqual({m["table"] for m in refund["tables_mutated"]}, {"Refund"})
        self.assertEqual({s["supplier"] for s in refund["suppliers_called"]}, {"Stripe", "SendGrid"})
        self.assertTrue(any(g["kind"] == "AUTH_GUARD" and g["mechanism"] == "CurrentUser" for g in refund["auth_guards"]))

        findings = {(f["kind"], f["route"]): f for f in report["findings"]}
        self.assertIn(("MONEY_PATH_CANDIDATE", "POST /api/v1/refunds"), findings)
        self.assertTrue(findings[("MONEY_PATH_CANDIDATE", "POST /api/v1/refunds")]["guarded_in_syntax"])

        signed_wh = findings[("WEBHOOK_STATE_MUTATION", "POST /api/v1/webhooks/stripe")]
        self.assertTrue(signed_wh["signature_verified_in_syntax"])
        self.assertEqual(signed_wh["severity"], "HIGH")

        unsigned_wh = findings[("WEBHOOK_STATE_MUTATION", "POST /api/v1/webhooks/unsigned")]
        self.assertFalse(unsigned_wh["signature_verified_in_syntax"])
        self.assertEqual(unsigned_wh["severity"], "CRITICAL")

        self.assertIn(("UNGUARDED_MUTATION_CANDIDATE", "DELETE /api/v1/payments/{payment_id}"), findings)
        # Login bootstrap route must not be flagged as an unguarded mutation candidate
        self.assertNotIn(("UNGUARDED_MUTATION_CANDIDATE", "POST /api/v1/login/access-token"), findings)

        md = cold_flows.markdown(report)
        self.assertIn("MONEY_PATH_CANDIDATE", md)
        self.assertIn("POST /api/v1/refunds", md)
        self.assertIn("Execution authorized: false", md)


class ColdFlowsTypeScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ontologyex-flows-ts-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        _write(
            self.tmp,
            {
                "package.json": '{"name": "next-shop", "dependencies": {"next": "15.0.0", "stripe": "17.0.0", "@prisma/client": "6.0.0"}}',
                "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}',
                "prisma/schema.prisma": (
                    "model Order {\n  id String @id\n}\n\n"
                    "model AuditLog {\n  id String @id\n}\n"
                ),
                "src/lib/billing.ts": (
                    "import Stripe from 'stripe';\n"
                    "const stripe = new Stripe(process.env.STRIPE_KEY!);\n"
                    "export async function startStripeSession(orderId: string) {\n"
                    "  await prisma.auditLog.create({ data: { id: orderId } });\n"
                    "  return stripe.checkout.sessions.create({ mode: 'payment' });\n"
                    "}\n"
                ),
                "src/app/api/checkout/route.ts": (
                    "import { startStripeSession } from '@/lib/billing';\n"
                    "export async function POST(req: Request) {\n"
                    "  const session = await getServerSession();\n"
                    "  const order = await prisma.order.create({ data: { id: '1' } });\n"
                    "  return startStripeSession(order.id);\n"
                    "}\n"
                ),
                "src/server.ts": (
                    "import express from 'express';\n"
                    "const app = express();\n"
                    "app.post('/api/orders/cancel', requireAuth, async (req, res) => {\n"
                    "  await prisma.order.update({ where: { id: '1' }, data: {} });\n"
                    "  res.json({ ok: true });\n"
                    "});\n"
                    "app.post('/api/orders/nuke', async (req, res) => {\n"
                    "  await prisma.order.deleteMany({});\n"
                    "  res.json({ ok: true });\n"
                    "});\n"
                ),
            },
        )

    def test_nextjs_and_express_flows_and_mcp_redaction(self) -> None:
        report = cold_flows.analyze(self.tmp)
        by_label = {fl["label"]: fl for fl in report["flows"]}

        checkout = by_label["POST /api/checkout"]
        self.assertEqual([h["symbol"] for h in checkout["call_chain"]], ["startStripeSession"])
        self.assertEqual({m["table"] for m in checkout["tables_mutated"]}, {"Order", "AuditLog"})
        self.assertEqual({s["supplier"] for s in checkout["suppliers_called"]}, {"Stripe"})
        self.assertTrue(any(g["mechanism"] == "getServerSession" for g in checkout["auth_guards"]))

        unguarded = [f["route"] for f in report["findings"] if f["kind"] == "UNGUARDED_MUTATION_CANDIDATE"]
        self.assertEqual(unguarded, ["POST /api/orders/nuke"])

        # CLI `ontologyex flows` check
        proc = subprocess.run(
            [sys.executable, "-m", "ontologyex.cli", "flows", "--repo", str(self.tmp), "--finding", "MONEY_PATH_CANDIDATE"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        cli_out = json.loads(proc.stdout)
        self.assertEqual(len(cli_out["findings"]), 1)
        self.assertEqual(cli_out["findings"][0]["route"], "POST /api/checkout")

        # Control room `/api/flows` and MCP `trace_code_flows` with path redaction
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "control_room.py"), "--repo", str(self.tmp), "--port", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(lambda: (server.terminate(), server.wait(timeout=5)))
        base = f"http://127.0.0.1:{port}"
        for _ in range(120):
            try:
                urllib.request.urlopen(base + "/api/state", timeout=2).close()
                break
            except OSError:
                time.sleep(0.05)

        with urllib.request.urlopen(base + "/api/flows?format=markdown", timeout=15) as resp:
            self.assertIn("POST /api/checkout", resp.read().decode("utf-8"))

        policy_path = self.tmp / "policy.json"
        policy_path.write_text(
            json.dumps({
                "schema_version": 1,
                "allow_tools": ["trace_code_flows"],
                "deny_paths": ["src/lib/billing.ts"],
            }),
            encoding="utf-8",
        )
        audit_path = self.tmp / "audit.jsonl"
        tools = at.Tools(at.Source(base, None), at.load_policy(policy_path), at.Audit(audit_path, "claude", "Dana"), None)
        mcp_res = tools.call("trace_code_flows", {"finding": "MONEY_PATH_CANDIDATE"})
        self.assertFalse(mcp_res["execution_authorized"])
        serialized = json.dumps(mcp_res)
        self.assertNotIn("src/lib/billing.ts", serialized)
        self.assertIn(at.WITHHELD, serialized)


if __name__ == "__main__":
    unittest.main()
