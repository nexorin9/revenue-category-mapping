"""``python -m revenue_category`` 入口。

交付形态是批处理作业（形态由编排层锁定）：财务处在一台内网机器上，月结后第 2 个
工作日跑一条命令，产出可核对的导出包，人工在导出包里裁定歧义，确认后再一条命令
写回院内财务系统。六个子命令：run / confirm / submit / report / replay / doctor。
"""

from __future__ import annotations

import argparse
import sys

from revenue_category.adapters.base import AdapterError
from revenue_category.cli.commands import (
    cmd_confirm,
    cmd_doctor,
    cmd_report,
    cmd_replay,
    cmd_run,
    cmd_submit,
)
from revenue_category.cli.render import render_error


def build_parser() -> argparse.ArgumentParser:
    """命令行解析器：六个子命令。"""
    parser = argparse.ArgumentParser(
        prog="python -m revenue_category",
        description="收入费用归类系统 · 把 HIS 收入流水归入《医疗保障基金结算清单》14 类费用",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="<子命令>")

    # run
    p_run = sub.add_parser("run", help="跑一个账期批次：读入 → 归类 → 产出导出包")
    p_run.add_argument("--period", required=True, help="账期，格式 YYYY-MM")
    p_run.add_argument("--input", help="院内收入流水导出文件（xlsx / csv）")
    p_run.add_argument("--db-view", action="store_true", help="从 HIS 只读视图取数（凭据走 HIS_DB_*）")
    p_run.add_argument("--view", default=None, help="只读视图名，缺省用 HIS_DB_VIEW")
    p_run.add_argument("--api", action="store_true", help="从正式接口取数（凭据走 HIS_*）")
    p_run.add_argument("--api-page-mode", choices=("page", "cursor"), default="page",
                       help="接口分页模式：page 页码 / cursor 游标，默认 page")
    p_run.add_argument("--resume-state", default=None,
                       help="接口断点续跑状态文件；中断后重跑从已取页码继续")
    p_run.add_argument("--out-dir", default="out", help="导出包根目录，默认 out")
    p_run.add_argument("--hospital-map", default=None, help="院内对照表路径，默认随包口径表")
    p_run.add_argument("--dictionary-version", default=None, help="声明口径版本；不匹配则拒绝该批次")

    # confirm
    p_conf = sub.add_parser("confirm", help="解析待确认清单，回填裁定并重生成还原表")
    p_conf.add_argument("--period", required=True)
    p_conf.add_argument("--confirm-file", required=True, help="填好裁定的 待确认清单.csv")
    p_conf.add_argument("--out-dir", default="out")

    # submit
    p_sub = sub.add_parser("submit", help="把 confirmed 条目幂等写回院内财务系统")
    p_sub.add_argument("--period", required=True)
    p_sub.add_argument("--out-dir", default="out")

    # report
    p_rep = sub.add_parser("report", help="按期间出 14 类汇总与环比")
    p_rep.add_argument("--period", required=True)
    p_rep.add_argument("--previous", default=None, help="上期账期，缺省只出本期汇总")
    p_rep.add_argument("--drift-threshold", type=float, default=1.0, help="占比漂移阈值（百分点）")
    p_rep.add_argument("--out-dir", default="out")

    # replay
    p_rep2 = sub.add_parser("replay", help="按字典版本复算历史批次，支持段级重跑")
    p_rep2.add_argument("--period", required=True)
    p_rep2.add_argument("--version", default=None, help="口径版本号，缺省用当前版本")
    p_rep2.add_argument("--stage", default=None,
                        help="只重跑指定段：analyse / locate / verify / assign")
    p_rep2.add_argument("--out-dir", default="out")

    # doctor
    p_doc = sub.add_parser("doctor", help="自检环境变量、数据源、字典版本与模型端点")
    return parser


_HANDLERS = {
    "run": cmd_run,
    "confirm": cmd_confirm,
    "submit": cmd_submit,
    "report": cmd_report,
    "replay": cmd_replay,
    "doctor": cmd_doctor,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        sources = [bool(args.input), bool(args.db_view), bool(args.api)]
        if sum(sources) != 1:
            parser.error("run 的三个来源参数 --input / --db-view / --api 互斥且必选其一")

    handler = _HANDLERS.get(args.command)
    if handler is None:  # pragma: no cover - argparse 已拦
        parser.error(f"未知子命令：{args.command}")
    try:
        print(handler(args))
    except AdapterError as exc:
        reason = exc.args[0] if exc.args else str(exc)
        print(render_error(exc.code, affected=exc.affected, detail=reason))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
