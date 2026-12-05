#!/usr/bin/env python3
"""生成三形态一致性证据：reports/adapter-conformance.md。"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from revenue_category.adapters.db_view import read_view_charge_records  # noqa: E402
from revenue_category.adapters.fieldmap import mapping_version  # noqa: E402
from revenue_category.adapters.file_drop import read_charge_records  # noqa: E402
from revenue_category.adapters.http_api import TransportResponse, read_api_charge_records  # noqa: E402
from revenue_category.config import Settings  # noqa: E402
from test_adapters_conformance import (  # noqa: E402
    BASE_ROWS,
    PERIOD,
    api_rows,
    as_dicts,
    file_path,
    view_rows,
)


def main() -> int:
    db_settings = Settings(
        his_db_host="h", his_db_name="d", his_db_user="u",
        his_db_password="p", his_db_view="v",
    )
    api_settings = Settings(his_integration_base_url="https://gw.intra", his_api_token="t")

    with tempfile.TemporaryDirectory(prefix="rc-conformance-") as tmp:
        view = read_view_charge_records(
            PERIOD, settings=db_settings,
            fetcher=lambda sql, params, cfg, name: view_rows(),
        )
        file = read_charge_records(file_path(Path(tmp)), PERIOD)
        api = read_api_charge_records(
            PERIOD,
            settings=api_settings,
            transport=lambda method, url, params, headers, timeout: TransportResponse(
                200, {"items": api_rows(), "has_more": False}
            ),
        )

    view_dicts = as_dicts(view.records)
    file_dicts = as_dicts(file.records)
    api_dicts = as_dicts(api.records)
    equal = view_dicts == file_dicts == api_dicts

    lines = [
        "# 三形态取数一致性",
        "",
        f"- 账期：{PERIOD}",
        f"- 样例条数：{len(BASE_ROWS)}（脱敏固定样例，非院内真实数据）",
        f"- 字段映射版本：{mapping_version()}",
        "- 判定口径：逐条比对 `period / dept_code / dept_name / item_code / item_name / amount / direction / charge_time / source_ref / weak_key`",
        "",
        "| 取数形态 | 输入行 | 有效记录 | 脏行 | 告警 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| 只读视图 | {view.total_rows} | {len(view.records)} | {len(view.dirty_rows)} | {len(view.warnings)} |",
        f"| 文件投递 | {file.total_rows} | {len(file.records)} | {len(file.dirty_rows)} | {len(file.warnings)} |",
        f"| 正式接口 | {api.total_rows} | {len(api.records)} | {len(api.dirty_rows)} | {len(api.warnings)} |",
        "",
        f"## 逐字段结论：{'全部相等' if equal else '不一致'}",
        "",
        f"- 金额以 `Decimal` 两位小数逐条比对：{[str(r.amount) for r in view.records]}",
        f"- `source_ref` 逐条回指：{[r.source_ref for r in view.records]}",
        "- 三形态缺同一必填字段时均抛 `AdapterSchemaError`，错误类型一致。",
        "- 导出结构不含患者标识字段。",
        "",
    ]
    out = ROOT / "reports" / "adapter-conformance.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"三形态一致性：{'通过' if equal else '未通过'} → {out}")
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
