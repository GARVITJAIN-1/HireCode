import json

d = json.load(open("performance-tests/results/k6_all_summaries.json"))
for name, s in d.items():
    m = s["metrics"]
    dur = m.get("http_req_duration", {})
    reqs = m.get("http_reqs", {})
    err = m.get("app_error_rate", m.get("lifecycle_error_rate", {}))
    failed_cnt = m.get("app_failed_requests", m.get("lifecycle_failed_requests", {}))
    meta = s.get("_meta", {})
    print(f"=== {name} (wall={meta.get('wall_time_s')}s, thresh_breached={meta.get('threshold_breached')}) ===")
    print(
        f"  reqs={reqs.get('count')} rps={reqs.get('rate', 0):.2f} "
        f"app_err_rate={err.get('value', 0):.4f} failed_cnt={failed_cnt.get('count', 0)}"
    )
    print(
        f"  overall ms: avg={dur.get('avg', 0):.2f} min={dur.get('min', 0):.2f} p50={dur.get('med', 0):.2f} "
        f"p90={dur.get('p(90)', 0):.2f} p95={dur.get('p(95)', 0):.2f} "
        f"p99={dur.get('p(99)', 0):.2f} max={dur.get('max', 0):.2f}"
    )
    for k, tv in sorted(m.items()):
        if k.startswith("ep_"):
            print(
                f"    {k}: avg={tv.get('avg', 0):.2f} p50={tv.get('med', 0):.2f} "
                f"p90={tv.get('p(90)', 0):.2f} p95={tv.get('p(95)', 0):.2f} p99={tv.get('p(99)', 0):.2f} max={tv.get('max', 0):.2f}"
            )
    statuses = {k: v["count"] for k, v in m.items() if k.startswith("http_status_") and v.get("count", 0) > 0}
    print(f"  statuses={statuses}")
    print(f"  res={meta.get('resource_usage')}")
