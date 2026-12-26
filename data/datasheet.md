# Dataset descriptions

| Dataset | Origin | Current verification scope | File |
| --- | --- | --- | --- |
| `sarton-ch4-visible` | Reconstruction of eight customer satellites identifiable from the public figures and tables in Sarton du Jonchay's 2022 dissertation, Chapter 4 | Dataset construction, model construction, candidate export and regression tests. A full reproduction of the original ten-customer dataset is outside this scope. | [dataset_sarton_ch4_shortterm_visible.py](dataset_sarton_ch4_shortterm_visible.py) |
| `dataset_usecase*.py` | Earlier OOS/mission planning studies | Historical examples retained in the repository. Their results are outside the current GMCNF/MILP verification suite unless explicitly included in a registered test. | [data directory](./) |

For the installed package, use `build_visible_labeled_8geo_dataset(route_table=...)` or set `SARTON_CH4_ROUTE_TABLE`. The route table is maintained by CPN-Z3. See the [How-to guide](../docs/UserGuide.md) for an example.
