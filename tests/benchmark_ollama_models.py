#!/usr/bin/env python3
"""
Benchmark llama3.2 vs llama3.2:1b with the optimized Ollama pipeline.

Records first-token time and total time for the same 10 prompts.
Does not claim a winner unless measured results show one.
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
from modules.ai.ollama_provider import OllamaProvider
from modules.ai.system_prompt import PINGPAL_SYSTEM_INSTRUCTIONS
from modules.ai.route import needs_tools

PROMPTS = [
    "What is RAM?",
    "How do I connect a second monitor?",
    "Why does my laptop fan get loud?",
    "Can u check why my pc mad slow?",
    "What does an IP address do?",
    "My printer says offline but it is turned on.",
    "How do I move my pictures to a new computer?",
    "wifi cooked fr",
    "Clear the junk files.",
    "Internet works on my phone but not my laptop.",
]


def run_model(model: str) -> list:
    provider = OllamaProvider(model=model)
    health = provider.health_check()
    if not health.ready:
        return [{"model": model, "error": health.status, "message": health.message}]

    print(f"Warming {model}…", flush=True)
    provider.warm_model()
    rows = []
    for prompt in PROMPTS:
        include_tools = needs_tools(prompt)
        tools = None
        if include_tools:
            from modules.pingpal_tools import PingpalToolRegistry
            # Only send a small subset of relevant tools to reduce prompt size
            all_tools = PingpalToolRegistry().openai_tools()
            # Prefer network/disk/cleanup tools for these prompts; still allowlist-validated later
            preferred = {
                "check_disk_space", "check_memory_usage", "check_cpu_usage",
                "list_high_resource_processes", "run_full_network_diagnostic",
                "test_internet_connectivity", "check_printer_status",
                "clear_user_temp_files", "flush_dns_cache",
            }
            tools = [t for t in all_tools if t.get("name") in preferred] or all_tools[:6]

        started = time.time()
        first = None
        text = ""
        metrics = {}
        for event in provider.chat_stream(
            messages=[{"role": "user", "content": prompt}],
            tools=tools if include_tools else None,
            system_prompt=f"{PINGPAL_SYSTEM_INSTRUCTIONS}\nHost OS: darwin.",
        ):
            if event.get("type") == "token" and first is None:
                first = time.time()
            if event.get("type") == "done":
                resp = event.get("response")
                text = (resp.text if resp else "") or ""
                metrics = (resp.metrics if resp else {}) or {}
                if resp and resp.error_code:
                    metrics["error_code"] = resp.error_code

        row = {
            "model": model,
            "prompt": prompt,
            "tools_included": include_tools,
            "time_to_first_token_s": round((first - started), 3) if first else None,
            "total_response_time_s": round(time.time() - started, 3),
            "load_duration_s": metrics.get("load_duration_s"),
            "prompt_eval_duration_s": metrics.get("prompt_eval_duration_s"),
            "eval_duration_s": metrics.get("eval_duration_s"),
            "prompt_token_count": metrics.get("prompt_token_count"),
            "generated_token_count": metrics.get("generated_token_count"),
            "timed_out": bool(metrics.get("timed_out") or metrics.get("error_code") == "timeout"),
            "answer_preview": (text or "")[:180],
        }
        rows.append(row)
        print(
            f"[{model}] ttft={row['time_to_first_token_s']} total={row['total_response_time_s']} "
            f"tools={include_tools} | {prompt[:40]}",
            flush=True,
        )
    # Free VRAM/RAM before next model
    try:
        import subprocess
        subprocess.run(["ollama", "stop", model], check=False, capture_output=True)
    except Exception:
        pass
    return rows


def summarize(rows: list) -> dict:
    ok = [r for r in rows if r.get("total_response_time_s") is not None and not r.get("error")]
    if not ok:
        return {"count": 0}
    ttft = [r["time_to_first_token_s"] for r in ok if r.get("time_to_first_token_s") is not None]
    totals = [r["total_response_time_s"] for r in ok]
    return {
        "count": len(ok),
        "avg_ttft_s": round(sum(ttft) / len(ttft), 3) if ttft else None,
        "avg_total_s": round(sum(totals) / len(totals), 3),
        "max_total_s": max(totals),
        "timeouts": sum(1 for r in ok if r.get("timed_out")),
        "tools_on_count": sum(1 for r in ok if r.get("tools_included")),
    }


def main():
    models = ["llama3.2", "llama3.2:1b"]
    all_rows = []
    summaries = {}
    for model in models:
        rows = run_model(model)
        all_rows.extend(rows)
        summaries[model] = summarize(rows)

    # Compare only if both produced timings
    comparison = {"note": "No winner claimed unless both models returned timings."}
    a = summaries.get("llama3.2") or {}
    b = summaries.get("llama3.2:1b") or {}
    if a.get("avg_total_s") and b.get("avg_total_s"):
        faster = "llama3.2:1b" if b["avg_total_s"] < a["avg_total_s"] else "llama3.2"
        comparison = {
            "faster_avg_total": faster,
            "llama3.2_avg_total_s": a["avg_total_s"],
            "llama3.2_1b_avg_total_s": b["avg_total_s"],
            "llama3.2_avg_ttft_s": a.get("avg_ttft_s"),
            "llama3.2_1b_avg_ttft_s": b.get("avg_ttft_s"),
            "delta_total_s": round(a["avg_total_s"] - b["avg_total_s"], 3),
        }

    out = {
        "config": {
            "num_ctx": config.Config.OLLAMA_NUM_CTX,
            "num_predict": config.Config.OLLAMA_NUM_PREDICT,
            "temperature": config.Config.AI_TEMPERATURE,
            "timeout": config.Config.AI_REQUEST_TIMEOUT,
            "max_conversation_messages": config.Config.MAX_CONVERSATION_MESSAGES,
        },
        "summaries": summaries,
        "comparison": comparison,
        "rows": all_rows,
    }
    path = Path("test_results_ollama_benchmark.json")
    path.write_text(json.dumps(out, indent=2))
    print(json.dumps({"summaries": summaries, "comparison": comparison}, indent=2))
    print("Wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
