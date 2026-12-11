# MigrateX Batch Size Benchmark Report

- Generated at: `2026-12-11T11:03:42.330512+00:00`
- Dataset size: **100,000 customer records** (+ 100,000 linked accounts)

| Batch Size | Batches | Duration (s) | Throughput (rec/s) | Avg Batch (ms) | P95 Batch (ms) | RSS Delta (MB) | RSS Mem (MB) | Validation |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 500 | 200 | 12.662 | 7897.34 | 52.41 | 90.21 | 2.84 | 105.29 | PASSED |
| 1000 | 100 | 10.731 | 9318.42 | 94.46 | 122.43 | 0.5 | 136.0 | PASSED |
| 5000 | 20 | 9.504 | 10521.39 | 453.88 | 484.3 | -15.56 | 152.08 | PASSED |
