"""Tests for P29 Universal Software Contract Model & Cross-Ecosystem Extractor.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.semantic import (
    ContractEntityKind,
    UniversalEcosystem,
    UniversalSemanticExtractor,
)

runner = CliRunner()


def test_usm_extracts_all_six_ecosystems_and_ten_entity_kinds(tmp_path: Path):
    # 1. Python (FastAPI API + Service + DB + Auth + Queue + Config + Dep)
    py_dir = tmp_path / "polyglot"
    (py_dir / "backend").mkdir(parents=True)
    (py_dir / "backend" / "pyproject.toml").write_text(
        '[project]\nname="app"\ndependencies=["fastapi>=0.111.0"]\n',
        encoding="utf-8",
    )
    (py_dir / "backend" / ".env").write_text("DATABASE_URL=postgres://localhost/db\n", encoding="utf-8")
    (py_dir / "backend" / "main.py").write_text(
        """
from fastapi import FastAPI
app = FastAPI()
oauth2 = OAuth2PasswordBearer(tokenUrl="token")

class OrderTable:
    __tablename__ = "orders"

class OrderService:
    def process(self):
        self.emit("order.created")

@app.get("/api/orders")
def list_orders():
    topic = "orders-queue"
    return []
""",
        encoding="utf-8",
    )

    # 2. Angular / TypeScript
    ng_dir = py_dir / "ng_app"
    ng_dir.mkdir()
    (ng_dir / "package.json").write_text(
        json.dumps({"dependencies": {"@angular/core": "^19.0.0"}}),
        encoding="utf-8",
    )
    (ng_dir / "orders.service.ts").write_text(
        "@Injectable()\nexport class CartService {}\nexport const routes = [{ path: 'checkout' }];\n",
        encoding="utf-8",
    )

    # 3. React / JSX
    rx_dir = py_dir / "react_app"
    rx_dir.mkdir()
    (rx_dir / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^19.0.0"}}),
        encoding="utf-8",
    )
    (rx_dir / "App.tsx").write_text(
        "export function Dashboard() { return <RequireAuth><Route path='/dash' /></RequireAuth>; }\n",
        encoding="utf-8",
    )

    # 4. .NET / C#
    dn_dir = py_dir / "dotnet_app"
    dn_dir.mkdir()
    (dn_dir / "App.csproj").write_text(
        '<Project><ItemGroup><PackageReference Include="Microsoft.EntityFrameworkCore" Version="9.0.0" /></ItemGroup></Project>',
        encoding="utf-8",
    )
    (dn_dir / "OrdersController.cs").write_text(
        'public class BillingDbContext { public DbSet<Invoice> Invoices { get; set; } }\n'
        '[Authorize][HttpGet("invoices")] public IActionResult Get() => Ok();\n',
        encoding="utf-8",
    )

    # 5. Java
    jv_dir = py_dir / "java_app"
    jv_dir.mkdir()
    (jv_dir / "pom.xml").write_text(
        "<project><dependencies><dependency><groupId>org.springframework.boot</groupId>"
        "<artifactId>spring-boot-starter-web</artifactId><version>3.3.0</version></dependency></dependencies></project>",
        encoding="utf-8",
    )
    (jv_dir / "OrderController.java").write_text(
        '@GetMapping("/v1/java-orders") public String get() { return "ok"; }\n',
        encoding="utf-8",
    )

    # 6. Go
    go_dir = py_dir / "go_app"
    go_dir.mkdir()
    (go_dir / "go.mod").write_text("module example.com/app\ngo 1.23\nrequire github.com/gin-gonic/gin v1.10.0\n", encoding="utf-8")
    (go_dir / "server.go").write_text(
        'package main\ntype PaymentService struct {}\nfunc HealthCheck() {}\n',
        encoding="utf-8",
    )

    model = UniversalSemanticExtractor.extract(py_dir)

    assert set(model.ecosystems_detected) == {
        UniversalEcosystem.ANGULAR,
        UniversalEcosystem.DOTNET,
        UniversalEcosystem.GO,
        UniversalEcosystem.JAVA,
        UniversalEcosystem.PYTHON,
        UniversalEcosystem.REACT,
    }
    kinds_present = {e.entity_kind for e in model.elements}
    for required_kind in ContractEntityKind:
        assert required_kind in kinds_present, f"Missing contract kind: {required_kind}"

    # Determinism check: second extraction yields identical contract hash
    model2 = UniversalSemanticExtractor.extract(py_dir)
    assert model.contract_sha256 == model2.contract_sha256


def test_usm_diff_and_cli_invocation(tmp_path: Path):
    before = tmp_path / "before"
    after = tmp_path / "after"
    before.mkdir()
    after.mkdir()

    (before / "app.py").write_text(
        '@app.get("/api/users")\ndef get_users(): return []\n',
        encoding="utf-8",
    )
    (after / "app.py").write_text(
        '@app.get("/api/v2/users")\ndef get_users(): return []\n',
        encoding="utf-8",
    )

    diff = UniversalSemanticExtractor.diff_repositories(before, after)
    assert diff.equivalent is False
    assert diff.breaking_count == 1
    assert any(i.change_type == "removed" and i.canonical_id == "api:GET:/api/users" for i in diff.items)

    res_extract = runner.invoke(app, ["usm", "extract", "--repo", str(after), "--json"])
    assert res_extract.exit_code == 0, res_extract.output
    parsed = json.loads(res_extract.stdout)
    assert parsed["counts_by_kind"]["api"] == 1

    res_alias = runner.invoke(app, ["semantic", "model", "--repo", str(after), "--json"])
    assert res_alias.exit_code == 0, res_alias.output

    res_diff = runner.invoke(
        app, ["usm", "diff", "--before", str(before), "--after", str(after), "--json"]
    )
    assert res_diff.exit_code == 0, res_diff.output
    diff_json = json.loads(res_diff.stdout)
    assert diff_json["breaking_count"] == 1
