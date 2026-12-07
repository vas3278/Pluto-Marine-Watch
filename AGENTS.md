# RTL development rules

Before creating or renaming any RTL or testbench identifier, check it against
`fpga/systemverilog_keywords.txt` (IEEE 1800-2017 Annex B, including legacy
Verilog keywords). The list is case-sensitive; prefer descriptive compound
names rather than case changes or escaped identifiers.

- Modules: `pmw_<function>`; testbenches: `tb_<function>`.
- Signals and arrays: descriptive snake_case, e.g. `cross_product`,
  `bin_pipe`, `sample_count`, `channel_index`.
- Check module, instance, port, parameter, variable, function, task,
  generate-block and typedef names, not only signals.
- Run the Icarus SystemVerilog regression (`python fpga/testbench/run.py`)
  and check CI logs before declaring a block verified.
- Keep the candidate marine plan and reference arithmetic intact unless
  a documented change requires updating both reference and RTL tests.
- Do not claim hardware timing or utilization from simulation.

Reference: IEEE Std 1800-2017 Annex B; cross-check against the keyword tables
in sv2v and universal-ctags. The project currently compiles in Icarus -g2012
mode; this is a conservative identifier blacklist, not a syntax parser.

## Required development record
Every implementation or fix must include relevant executable regression tests and CI registration, or an explicit reason why a test requires hardware. Update TODO.md in the same work pass with commit, actual test evidence, pending/failure status and next action. Update README and affected architecture docs when behavior or architecture changes. Never mark pending CI as PASS. Preserve main and release version.
