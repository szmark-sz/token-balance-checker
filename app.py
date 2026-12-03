# -*- coding: utf-8 -*-
"""
Token Balance Checker — AI API 余额/用量查询桌面工具

支持 DeepSeek、OpenRouter、硅基流动、Moonshot/Kimi、Novita、Stability、
ElevenLabs、OpenAI/Anthropic（Admin Key 查消费），以及通用中转站和
任意服务商的自定义 JSON 接口。零第三方依赖，Python 3.9+ 即可运行。

运行：python app.py
打包：见 build.bat（PyInstaller）
"""

import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import providers
import storage

APP_TITLE = "Token Balance Checker — API 余额查询"
COLUMNS = ("label", "provider", "key", "balance", "used", "total", "status", "updated", "detail")
HEADERS = {
    "label": "名称",
    "provider": "服务商",
    "key": "密钥",
    "balance": "剩余余额",
    "used": "已用",
    "total": "总额度",
    "status": "状态",
    "updated": "更新时间",
    "detail": "备注",
}
WIDTHS = {"label": 110, "provider": 130, "key": 90, "balance": 120, "used": 90,
          "total": 90, "status": 60, "updated": 80, "detail": 260}


class AccountDialog(tk.Toplevel):
    """添加 / 编辑账号对话框。"""

    def __init__(self, parent, account=None):
        super().__init__(parent)
        self.title("编辑账号" if account else "添加账号")
        self.resizable(False, False)
        self.result = None
        self.account = account or {}

        provider_ids = list(providers.PROVIDERS.keys())
        self.provider_var = tk.StringVar(value=self.account.get("provider", provider_ids[0]))

        frame = ttk.Frame(self, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frame, text="服务商：").grid(row=0, column=0, sticky="e", pady=4)
        self.provider_box = ttk.Combobox(
            frame,
            textvariable=self.provider_var,
            values=[providers.PROVIDERS[p]["name"] for p in provider_ids],
            state="readonly",
            width=34,
        )
        self.provider_box.grid(row=0, column=1, sticky="w", pady=4)
        if self.account.get("provider") in provider_ids:
            self.provider_box.current(provider_ids.index(self.account["provider"]))
        else:
            self.provider_box.current(0)
        self.provider_box.bind("<<ComboboxSelected>>", self._on_provider_change)

        ttk.Label(frame, text="名称：").grid(row=1, column=0, sticky="e", pady=4)
        self.label_var = tk.StringVar(value=self.account.get("label", ""))
        ttk.Entry(frame, textvariable=self.label_var, width=36).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="API Key：").grid(row=2, column=0, sticky="e", pady=4)
        self.key_var = tk.StringVar(value=self.account.get("api_key", ""))
        self.key_entry = ttk.Entry(frame, textvariable=self.key_var, width=36, show="*")
        self.key_entry.grid(row=2, column=1, sticky="w", pady=4)

        self.show_key_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="显示密钥", variable=self.show_key_var,
                        command=self._toggle_key).grid(row=3, column=1, sticky="w")

        self.base_label = ttk.Label(frame, text="Base URL：")
        self.base_label.grid(row=4, column=0, sticky="e", pady=4)
        self.base_var = tk.StringVar(value=self.account.get("base_url", ""))
        self.base_entry = ttk.Entry(frame, textvariable=self.base_var, width=36)
        self.base_entry.grid(row=4, column=1, sticky="w", pady=4)

        self.hint_var = tk.StringVar(value="")
        ttk.Label(frame, textvariable=self.hint_var, foreground="#666666").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(6, 2))

        # 自定义 JSON 接口的附加字段（仅该服务商显示）
        extra_old = self.account.get("extra") or {}
        self.extra_frame = ttk.LabelFrame(frame, text="自定义接口字段", padding=8)
        self.extra_frame.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.extra_vars = {}
        extra_rows = [
            ("balance_path", "余额字段路径*", "如 data.balance 或 balances.0.amount"),
            ("used_path", "已用字段路径", "可空"),
            ("total_path", "总额字段路径", "可空"),
            ("divisor", "除数", "如金额以万分之一计时填 10000，默认 1"),
            ("currency", "币种/单位", "如 USD、CNY、credits，默认 USD"),
        ]
        for i, (key, label, ph) in enumerate(extra_rows):
            ttk.Label(self.extra_frame, text=label + "：").grid(row=i, column=0, sticky="e", pady=2)
            var = tk.StringVar(value=str(extra_old.get(key, "")))
            self.extra_vars[key] = var
            ttk.Entry(self.extra_frame, textvariable=var, width=36).grid(row=i, column=1, sticky="w", pady=2)
            ttk.Label(self.extra_frame, text=ph, foreground="#888888").grid(row=i, column=2, sticky="w", padx=4)
        ttk.Label(self.extra_frame, text="鉴权方式：").grid(row=5, column=0, sticky="e", pady=2)
        self.auth_var = tk.StringVar(value=extra_old.get("auth", "bearer"))
        self.auth_box = ttk.Combobox(
            self.extra_frame, textvariable=self.auth_var,
            values=["bearer", "x-api-key", "none"], state="readonly", width=12,
        )
        self.auth_box.grid(row=5, column=1, sticky="w", pady=2)
        ttk.Label(self.extra_frame, text="bearer = Authorization 头", foreground="#888888").grid(
            row=5, column=2, sticky="w", padx=4)

        btns = ttk.Frame(frame)
        btns.grid(row=7, column=0, columnspan=2, pady=(10, 0))
        ttk.Button(btns, text="保存", command=self._on_save).pack(side="left", padx=6)
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="left", padx=6)

        self._on_provider_change()
        self.transient(parent)
        self.grab_set()
        self.wait_window(self)

    def _current_provider_id(self):
        idx = self.provider_box.current()
        return list(providers.PROVIDERS.keys())[idx]

    def _on_provider_change(self, _event=None):
        pid = self._current_provider_id()
        info = providers.PROVIDERS[pid]
        self.hint_var.set("提示：" + info["key_hint"])
        state = "normal" if info["needs_base_url"] else "disabled"
        self.base_entry.configure(state=state)
        self.base_label.configure(text="接口 URL：" if info.get("needs_extra") else "Base URL：")
        if info["needs_base_url"] and not self.base_var.get():
            self.base_var.set("https://")
        if info.get("needs_extra"):
            self.extra_frame.grid()
        else:
            self.extra_frame.grid_remove()

    def _toggle_key(self):
        self.key_entry.configure(show="" if self.show_key_var.get() else "*")

    def _on_save(self):
        pid = self._current_provider_id()
        label = self.label_var.get().strip() or providers.PROVIDERS[pid]["name"]
        api_key = self.key_var.get().strip()
        base_url = self.base_var.get().strip()
        if not api_key:
            messagebox.showwarning("提示", "请填写 API Key", parent=self)
            return
        if providers.PROVIDERS[pid]["needs_base_url"] and not base_url:
            messagebox.showwarning("提示", "该服务商需要填写 Base URL", parent=self)
            return
        extra = self.account.get("extra") or {}
        if providers.PROVIDERS[pid].get("needs_extra"):
            extra = {k: v.get().strip() for k, v in self.extra_vars.items()}
            extra["auth"] = self.auth_var.get()
            if not extra.get("balance_path"):
                messagebox.showwarning("提示", "自定义接口需要填写「余额字段路径」", parent=self)
                return
        self.result = {
            "id": self.account.get("id"),
            "provider": pid,
            "label": label,
            "api_key": api_key,
            "base_url": base_url,
            "extra": extra,
        }
        self.destroy()


class MainApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1080x520")
        self.minsize(900, 420)

        self.cfg = storage.load_config()
        self.results = {}          # account_id -> providers.BalanceResult
        self.updated_at = {}       # account_id -> "HH:MM:SS"
        self.result_queue = queue.Queue()
        self._auto_job = None

        self._build_ui()
        self._reload_table()
        self.after(150, self._poll_queue)
        self._schedule_auto_refresh()

    # ------------------------------------------------------------ UI

    def _build_ui(self):
        toolbar = ttk.Frame(self, padding=(10, 8))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="添加账号", command=self._add_account).pack(side="left")
        ttk.Button(toolbar, text="编辑", command=self._edit_account).pack(side="left", padx=4)
        ttk.Button(toolbar, text="删除", command=self._delete_account).pack(side="left")
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(toolbar, text="查询选中", command=self._query_selected).pack(side="left")
        ttk.Button(toolbar, text="查询全部", command=self._query_all).pack(side="left", padx=4)

        ttk.Label(toolbar, text="自动刷新（分钟，0=关）：").pack(side="left", padx=(16, 2))
        self.auto_var = tk.StringVar(value=str(self.cfg["settings"].get("auto_refresh_min", 0)))
        spin = ttk.Spinbox(toolbar, from_=0, to=1440, width=6, textvariable=self.auto_var,
                           command=self._on_auto_change)
        spin.pack(side="left")
        spin.bind("<Return>", lambda _e: self._on_auto_change())

        self.status_var = tk.StringVar(value="就绪。密钥只保存在本机，不会上传。")
        ttk.Label(self, textvariable=self.status_var, padding=(10, 2)).pack(fill="x")

        self.tree = ttk.Treeview(self, columns=COLUMNS, show="headings", selectmode="extended")
        for col in COLUMNS:
            self.tree.heading(col, text=HEADERS[col])
            self.tree.column(col, width=WIDTHS[col], anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=(2, 10))
        self.tree.bind("<Double-1>", lambda _e: self._edit_account())

    # ------------------------------------------------------------ 数据

    def _reload_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for acc in self.cfg["accounts"]:
            self.tree.insert("", "end", iid=acc["id"], values=self._row_values(acc))

    def _row_values(self, acc):
        provider_name = providers.PROVIDERS.get(acc["provider"], {}).get("name", acc["provider"])
        r = self.results.get(acc["id"])
        if r is None:
            status, balance, used, total, detail = "未查询", "", "", "", ""
        elif r.ok:
            status, balance, used, total, detail = "正常", r.balance, r.used, r.total, r.detail
        else:
            status, balance, used, total, detail = "失败", "", "", "", r.detail
        return (
            acc["label"],
            provider_name,
            storage.mask_key(acc["api_key"]),
            balance,
            used,
            total,
            status,
            self.updated_at.get(acc["id"], ""),
            detail,
        )

    def _refresh_row(self, account_id):
        for acc in self.cfg["accounts"]:
            if acc["id"] == account_id:
                self.tree.item(account_id, values=self._row_values(acc))
                break

    # ------------------------------------------------------------ 账号操作

    def _selected_ids(self):
        return list(self.tree.selection())

    def _add_account(self):
        dlg = AccountDialog(self)
        if dlg.result:
            acc = storage.new_account(
                dlg.result["provider"], dlg.result["label"],
                dlg.result["api_key"], dlg.result["base_url"],
                dlg.result.get("extra"),
            )
            self.cfg["accounts"].append(acc)
            storage.save_config(self.cfg)
            self._reload_table()
            self._query_accounts([acc["id"]])

    def _edit_account(self):
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo("提示", "请先选中一行")
            return
        acc_id = ids[0]
        acc = next((a for a in self.cfg["accounts"] if a["id"] == acc_id), None)
        if not acc:
            return
        dlg = AccountDialog(self, acc)
        if dlg.result:
            acc.update({k: dlg.result[k] for k in ("provider", "label", "api_key", "base_url", "extra")})
            storage.save_config(self.cfg)
            self.results.pop(acc_id, None)
            self._refresh_row(acc_id)
            self._query_accounts([acc_id])

    def _delete_account(self):
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo("提示", "请先选中要删除的行")
            return
        if not messagebox.askyesno("确认", "删除选中的 %d 个账号？" % len(ids)):
            return
        self.cfg["accounts"] = [a for a in self.cfg["accounts"] if a["id"] not in ids]
        storage.save_config(self.cfg)
        for i in ids:
            self.results.pop(i, None)
            self.updated_at.pop(i, None)
        self._reload_table()

    # ------------------------------------------------------------ 查询

    def _query_selected(self):
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo("提示", "请先选中要查询的行")
            return
        self._query_accounts(ids)

    def _query_all(self):
        self._query_accounts([a["id"] for a in self.cfg["accounts"]])

    def _query_accounts(self, account_ids):
        accounts = [a for a in self.cfg["accounts"] if a["id"] in account_ids]
        if not accounts:
            return
        self.status_var.set("正在查询 %d 个账号…" % len(accounts))

        def worker(acc):
            result = providers.query_balance(
                acc["provider"], acc["api_key"], acc.get("base_url", ""), acc.get("extra") or None
            )
            self.result_queue.put((acc["id"], result))

        for acc in accounts:
            threading.Thread(target=worker, args=(acc,), daemon=True).start()

    def _poll_queue(self):
        try:
            while True:
                acc_id, result = self.result_queue.get_nowait()
                self.results[acc_id] = result
                self.updated_at[acc_id] = time.strftime("%H:%M:%S")
                self._refresh_row(acc_id)
        except queue.Empty:
            pass
        ok = sum(1 for r in self.results.values() if r.ok)
        fail = sum(1 for r in self.results.values() if not r.ok)
        if self.results:
            self.status_var.set("已查询：正常 %d，失败 %d。密钥只保存在本机，不会上传。" % (ok, fail))
        self.after(150, self._poll_queue)

    # ------------------------------------------------------------ 自动刷新

    def _on_auto_change(self):
        try:
            minutes = int(self.auto_var.get())
        except ValueError:
            minutes = 0
        self.cfg["settings"]["auto_refresh_min"] = max(0, minutes)
        storage.save_config(self.cfg)
        self._schedule_auto_refresh()

    def _schedule_auto_refresh(self):
        if self._auto_job is not None:
            self.after_cancel(self._auto_job)
            self._auto_job = None
        minutes = self.cfg["settings"].get("auto_refresh_min", 0) or 0
        if minutes > 0:
            self._auto_job = self.after(minutes * 60 * 1000, self._auto_refresh_tick)

    def _auto_refresh_tick(self):
        self._query_all()
        self._schedule_auto_refresh()


def main():
    app = MainApp()
    app.mainloop()


if __name__ == "__main__":
    main()
