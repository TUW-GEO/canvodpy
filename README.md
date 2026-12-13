# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/TUW-GEO/canvodpy/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                                            |    Stmts |     Miss |   Cover |   Missing |
|-------------------------------------------------------------------------------- | -------: | -------: | ------: | --------: |
| canvodpy/src/canvodpy/\_\_init\_\_.py                                           |       72 |        0 |    100% |           |
| canvodpy/src/canvodpy/api.py                                                    |      196 |       39 |     80% |123-125, 130, 135, 266-268, 271, 509-511, 551-552, 606-611, 649-658, 724-726, 733, 745-758, 816-825, 868 |
| canvodpy/src/canvodpy/cli/\_\_init\_\_.py                                       |        0 |        0 |    100% |           |
| canvodpy/src/canvodpy/cli/app.py                                                |      104 |       10 |     90% |146-152, 237-240, 244 |
| canvodpy/src/canvodpy/cli/banner.py                                             |      132 |        7 |     95% |140, 163-164, 168-169, 213-214 |
| canvodpy/src/canvodpy/cli/config.py                                             |      425 |      159 |     63% |219-224, 347-351, 366, 439-455, 459, 461-463, 465-467, 476, 617-621, 637-639, 647-648, 656-660, 708-733, 753-762, 777-849, 864-948, 963-971 |
| canvodpy/src/canvodpy/cli/dashboard.py                                          |      111 |       44 |     60% |81, 120-150, 156-164, 171-172, 175-183, 186-187, 190, 193-197, 202-203, 210-213, 216, 221, 224, 229-230, 258 |
| canvodpy/src/canvodpy/cli/dashboards/\_\_init\_\_.py                            |        0 |        0 |    100% |           |
| canvodpy/src/canvodpy/cli/dashboards/charts.py                                  |      112 |        7 |     94% |35, 172, 202, 219-220, 229-230 |
| canvodpy/src/canvodpy/cli/dashboards/comparison.py                              |       58 |        1 |     98% |        51 |
| canvodpy/src/canvodpy/cli/dashboards/export.py                                  |       45 |        2 |     96% |    34, 36 |
| canvodpy/src/canvodpy/cli/dashboards/performance.py                             |      380 |      336 |     12% |24-418, 438-445, 463-498, 506-511, 518-519, 524-560, 567-570, 575-601, 606-622, 627-635, 640-641, 646-659, 664-685, 690-714, 719-771, 776-789, 794-815, 820-834, 849-1095, 1100-1102, 1106 |
| canvodpy/src/canvodpy/cli/dashboards/shutdown.py                                |       22 |        1 |     95% |        55 |
| canvodpy/src/canvodpy/cli/doctor.py                                             |       74 |       10 |     86% |33, 39-40, 46-47, 112-115, 134-138 |
| canvodpy/src/canvodpy/cli/logs.py                                               |      118 |        7 |     94% |41, 56-58, 125-126, 203 |
| canvodpy/src/canvodpy/cli/options.py                                            |       44 |        0 |    100% |           |
| canvodpy/src/canvodpy/cli/perf\_dashboard.py                                    |       28 |       19 |     32% |     53-81 |
| canvodpy/src/canvodpy/cli/run.py                                                |      305 |       42 |     86% |95-97, 150-151, 251, 327-333, 337-342, 349-351, 354, 476-505, 520, 556, 620, 625, 845-850, 873-874, 878-879, 909 |
| canvodpy/src/canvodpy/cli/stac.py                                               |       36 |        0 |    100% |           |
| canvodpy/src/canvodpy/cli/store.py                                              |      919 |      136 |     85% |50-53, 101-102, 203-205, 292-293, 296, 315, 331-332, 340-343, 487-489, 595-598, 624, 710, 745, 770-771, 792-798, 812-815, 817-825, 841-844, 846-847, 961-965, 1000-1004, 1050, 1053-1055, 1270-1275, 1278-1282, 1294, 1350-1353, 1375, 1383-1387, 1391, 1398-1404, 1472-1474, 1522, 1648-1651, 1782-1783, 1786-1787, 1859, 1870-1909, 1922-1925, 1939-1940, 1969-1970, 1975-1977, 2001-2006, 2024, 2063, 2132, 2135-2136, 2139, 2149-2150, 2177, 2258-2272, 2302, 2308-2309 |
| canvodpy/src/canvodpy/cli/store\_interact.py                                    |       62 |        2 |     97% |  119, 181 |
| canvodpy/src/canvodpy/cli/theme.py                                              |       56 |        1 |     98% |       281 |
| canvodpy/src/canvodpy/cli/vod.py                                                |       62 |       49 |     21% |27-31, 83-109, 114-121, 127-129, 168-204, 208 |
| canvodpy/src/canvodpy/demo.py                                                   |      138 |        9 |     93% |169, 212-214, 318-321, 339, 347 |
| canvodpy/src/canvodpy/diagnostics/\_\_init\_\_.py                               |        2 |        2 |      0% |       6-8 |
| canvodpy/src/canvodpy/diagnostics/sbf\_timing\_diagnostics\_new\_api.py         |       96 |       96 |      0% |    13-225 |
| canvodpy/src/canvodpy/diagnostics/timing\_diagnostics\_new\_api.py              |       92 |       92 |      0% |    13-214 |
| canvodpy/src/canvodpy/diagnostics/timing\_diagnostics\_script.py                |       97 |       97 |      0% |     3-208 |
| canvodpy/src/canvodpy/factories.py                                              |      145 |       10 |     93% |266, 288-289, 295-299, 330, 342, 353, 357-358 |
| canvodpy/src/canvodpy/fluent.py                                                 |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/functional.py                                             |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/globals.py                                                |        9 |        9 |      0% |      8-50 |
| canvodpy/src/canvodpy/logging/\_\_init\_\_.py                                   |        7 |        0 |    100% |           |
| canvodpy/src/canvodpy/logging/context.py                                        |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/logging/logging\_config.py                                |      262 |       17 |     94% |65, 116-119, 145, 191, 205, 271, 358-361, 408, 574-577, 750 |
| canvodpy/src/canvodpy/logging/run\_context.py                                   |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/logging/run\_history\_handler.py                          |       76 |        4 |     95% |115, 128, 130, 132 |
| canvodpy/src/canvodpy/logging/stage\_timer.py                                   |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/orchestrator/\_\_init\_\_.py                              |       14 |        7 |     50% |     38-46 |
| canvodpy/src/canvodpy/orchestrator/data\_check.py                               |      208 |       19 |     91% |176, 211, 223-236, 342-344, 432-433, 477-481, 499 |
| canvodpy/src/canvodpy/orchestrator/derived\_updates.py                          |       28 |        0 |    100% |           |
| canvodpy/src/canvodpy/orchestrator/discovery.py                                 |      356 |       14 |     96% |151, 218-223, 324-325, 430, 579-580, 633-634, 718, 899-907 |
| canvodpy/src/canvodpy/orchestrator/file\_worker.py                              |      165 |       28 |     83% |59-63, 137-138, 250-251, 300-319, 331-333, 351-356, 379, 443-458, 691 |
| canvodpy/src/canvodpy/orchestrator/forked\_writes.py                            |      180 |       23 |     87% |203-208, 229-232, 241, 247-250, 254, 256-257, 355-356, 399-401 |
| canvodpy/src/canvodpy/orchestrator/interpolator.py                              |        2 |        2 |      0% |      8-10 |
| canvodpy/src/canvodpy/orchestrator/matcher.py                                   |        2 |        2 |      0% |       7-9 |
| canvodpy/src/canvodpy/orchestrator/memory\_budget.py                            |       91 |        1 |     99% |       186 |
| canvodpy/src/canvodpy/orchestrator/pipeline.py                                  |     1070 |      213 |     80% |191-192, 220-231, 297, 319-320, 322, 330-333, 335-341, 354-356, 475-476, 840, 851, 959-976, 1222-1231, 1265, 1279, 1303-1305, 1335-1417, 1441, 1470-1471, 1507-1518, 1527, 1557, 1653-1679, 1691, 1701, 1806, 1863-1871, 1882-1887, 2037, 2080-2088, 2091-2095, 2097-2098, 2127, 2143-2279, 2326, 2471, 2541, 2548, 2617-2625, 2649-2654, 2683-2685, 2753, 2769-2776, 2792, 2956-2957, 3015-3016, 3042, 3054-3058, 3074-3077, 3094-3095, 3098, 3103, 3151-3172 |
| canvodpy/src/canvodpy/orchestrator/processor.py                                 |     1731 |      632 |     63% |290-313, 323-330, 340-348, 380-402, 425, 589-684, 714-718, 776-780, 918, 929-934, 942, 987-1000, 1024-1030, 1038, 1046, 1113-1119, 1205-1235, 1247-1272, 1294, 1335-1347, 1386, 1402-1409, 1423-1427, 1446, 1462-1469, 1518-1628, 1725, 1828-1831, 1864-2002, 2030-2031, 2049, 2110-2111, 2123, 2145-2150, 2425-2426, 2444-2457, 2475-2482, 2507-2508, 2619, 2695-2700, 2866, 2884, 2928, 2931, 2953, 2999, 3057-3063, 3087, 3176, 3345, 3402, 3404, 3432, 3513-3518, 3531, 3583, 3659-3660, 3728, 3849, 3853, 3885-3905, 3942-3954, 4032-4036, 4106-4108, 4120-4121, 4176-4177, 4183-4196, 4215-4240, 4271-4272, 4350-4356, 4396, 4440-4442, 4479-4494, 4543-4548, 4551, 4560-4569, 4580, 4631-4639, 4656, 4660-4666, 4669-4670, 4693, 4700-4727, 4781-4828, 4896-5278, 5300-5335, 5365-5456, 5459 |
| canvodpy/src/canvodpy/orchestrator/resources.py                                 |      157 |       15 |     90% |35-36, 199-200, 226, 244-247, 256-257, 282-283, 365-366 |
| canvodpy/src/canvodpy/orchestrator/run\_dates.py                                |       11 |        0 |    100% |           |
| canvodpy/src/canvodpy/orchestrator/store\_retry.py                              |       51 |        8 |     84% |68, 91-102, 175 |
| canvodpy/src/canvodpy/orchestrator/vod\_phase.py                                |      255 |       44 |     83% |165-171, 189-247, 266-267, 329, 550-559 |
| canvodpy/src/canvodpy/orchestrator/vod\_reconcile.py                            |       54 |        0 |    100% |           |
| canvodpy/src/canvodpy/run\_history.py                                           |      434 |       25 |     94% |369, 378, 380, 812-813, 859, 1061, 1068-1070, 1151-1154, 1286-1287, 1291, 1303-1304, 1330, 1346-1355, 1361-1363 |
| canvodpy/src/canvodpy/utils/\_\_init\_\_.py                                     |        0 |        0 |    100% |           |
| canvodpy/src/canvodpy/utils/history.py                                          |        4 |        0 |    100% |           |
| canvodpy/src/canvodpy/vod\_calculation.py                                       |       23 |        1 |     96% |        58 |
| canvodpy/src/canvodpy/vod\_computer.py                                          |      226 |       62 |     73% |129-147, 152-159, 215, 293, 425-430, 466-518, 522-543, 557-572, 694-695, 818-819 |
| canvodpy/src/canvodpy/workflow.py                                               |        2 |        0 |    100% |           |
| canvodpy/src/canvodpy/workflows/\_\_init\_\_.py                                 |        9 |        0 |    100% |           |
| canvodpy/src/canvodpy/workflows/tasks.py                                        |      206 |        5 |     98% |270, 622-625, 690-691 |
| packages/canvod-auxiliary/src/canvod/auxiliary/\_\_init\_\_.py                  |       17 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/\_internal/\_\_init\_\_.py       |        3 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/\_internal/units.py              |        5 |        1 |     80% |        16 |
| packages/canvod-auxiliary/src/canvod/auxiliary/augmentation.py                  |       35 |       11 |     69% |   143-155 |
| packages/canvod-auxiliary/src/canvod/auxiliary/cache\_fingerprint.py            |       12 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/clock/\_\_init\_\_.py            |        4 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/clock/parser.py                  |       55 |       48 |     13% |40-61, 91-131, 149-159 |
| packages/canvod-auxiliary/src/canvod/auxiliary/clock/reader.py                  |       55 |       24 |     56% |77-81, 103, 124-141, 158-179, 196-218 |
| packages/canvod-auxiliary/src/canvod/auxiliary/clock/validator.py               |       32 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/container.py                     |       10 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/core/\_\_init\_\_.py             |        3 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/core/base.py                     |      144 |       32 |     78% |72, 77, 119-120, 152-160, 192-194, 233, 237-238, 253-254, 268, 275, 285-286, 307, 325, 330, 384-388, 422 |
| packages/canvod-auxiliary/src/canvod/auxiliary/core/downloader.py               |      183 |       71 |     61% |34, 105-107, 139, 143, 171, 179-181, 232-237, 252-257, 272, 282-292, 296, 317, 325-327, 330-332, 338-392, 420, 432, 436-437, 449-451 |
| packages/canvod-auxiliary/src/canvod/auxiliary/ephemeris/\_\_init\_\_.py        |        5 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/ephemeris/parser.py              |       91 |       79 |     13% |28-29, 46-141, 150-158, 178-179, 208-221, 225 |
| packages/canvod-auxiliary/src/canvod/auxiliary/ephemeris/provider.py            |      138 |       89 |     36% |125-136, 164-193, 197-222, 248-276, 290-306, 341-347, 373-387, 414-433, 483, 521-527, 531 |
| packages/canvod-auxiliary/src/canvod/auxiliary/ephemeris/reader.py              |       77 |       35 |     55% |78, 152-170, 174-189, 203-206, 225-249, 256-263 |
| packages/canvod-auxiliary/src/canvod/auxiliary/ephemeris/validator.py           |       36 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/interpolation/\_\_init\_\_.py    |        3 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/interpolation/day\_grid.py       |       31 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/interpolation/interpolator.py    |      238 |        9 |     96% |211, 582, 682, 694, 702, 743-747 |
| packages/canvod-auxiliary/src/canvod/auxiliary/matching/\_\_init\_\_.py         |        2 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/matching/dataset\_matcher.py     |       41 |        6 |     85% |128, 152, 172, 199, 239, 251 |
| packages/canvod-auxiliary/src/canvod/auxiliary/pipeline.py                      |      146 |        8 |     95% |283, 355-368, 487, 509 |
| packages/canvod-auxiliary/src/canvod/auxiliary/position/\_\_init\_\_.py         |        3 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/position/position.py             |       51 |        2 |     96% |   156-157 |
| packages/canvod-auxiliary/src/canvod/auxiliary/position/spherical\_coords.py    |       29 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/preprocessing.py                 |       28 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/products/\_\_init\_\_.py         |        3 |        0 |    100% |           |
| packages/canvod-auxiliary/src/canvod/auxiliary/products/check.py                |       95 |       38 |     60% |69-84, 118, 163-164, 169-193, 197 |
| packages/canvod-auxiliary/src/canvod/auxiliary/products/models.py               |      103 |       19 |     82% |109, 165-174, 190-204 |
| packages/canvod-auxiliary/src/canvod/auxiliary/products/registry\_config.py     |      144 |       12 |     92% |37, 132, 229, 311-321, 365, 446, 451 |
| packages/canvod-config/src/canvod/config/\_\_init\_\_.py                        |        3 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/loader.py                              |      118 |        5 |     96% |193, 201-202, 249-250 |
| packages/canvod-config/src/canvod/config/models/\_\_init\_\_.py                 |       14 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/aux\_data.py                    |       23 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/base.py                         |       26 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/compression.py                  |       41 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/logging.py                      |       27 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/metadata.py                     |       45 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/preprocessing.py                |       83 |        3 |     96% |205-209, 293 |
| packages/canvod-config/src/canvod/config/models/processing.py                   |       40 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/processing\_params.py           |       54 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/references.py                   |       18 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/root.py                         |       17 |        0 |    100% |           |
| packages/canvod-config/src/canvod/config/models/sids.py                         |       37 |        3 |     92% |     81-83 |
| packages/canvod-config/src/canvod/config/models/sites.py                        |      175 |        5 |     97% |463, 487-490 |
| packages/canvod-config/src/canvod/config/models/storage.py                      |       77 |        5 |     94% |296, 338-341 |
| packages/canvod-config/src/canvod/config/remote.py                              |      106 |        7 |     93% |131, 172-174, 271-273 |
| packages/canvod-config/src/canvod/config/settings\_help.py                      |      185 |        5 |     97% |132, 142, 309, 326-327 |
| packages/canvod-config/src/canvod/config/store\_names.py                        |       50 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/\_\_init\_\_.py                          |       21 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/\_internal/\_\_init\_\_.py               |        2 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/\_internal/cell\_lookup.py               |      119 |       10 |     92% |134-138, 147, 164, 167-168, 187, 189, 218 |
| packages/canvod-grids/src/canvod/grids/\_internal/geometry.py                   |       14 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/\_internal/grid\_dataset.py              |       88 |        3 |     97% |60, 148, 185 |
| packages/canvod-grids/src/canvod/grids/aggregation.py                           |      197 |       22 |     89% |235, 248-249, 252, 327, 497, 508, 525, 527, 541, 545, 568-572, 592-593, 602, 639, 648-650 |
| packages/canvod-grids/src/canvod/grids/analysis/\_\_init\_\_.py                 |       10 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/analysis/analysis\_storage.py            |        5 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/analysis/filtering.py                    |      215 |      130 |     40% |132, 155-171, 179, 202-223, 231, 257-264, 272, 298-303, 329-330, 338, 383, 412, 478-480, 499-511, 534-657, 661-666, 681, 692 |
| packages/canvod-grids/src/canvod/grids/analysis/masking.py                      |      132 |      111 |     16% |58-60, 91-109, 136-144, 172-183, 199-203, 219-223, 254-269, 296-303, 342-359, 396-410, 438-452, 463-489, 500-501, 512-513, 545-560, 583-585 |
| packages/canvod-grids/src/canvod/grids/analysis/per\_cell\_analysis.py          |      276 |      187 |     32% |88-89, 104, 117-135, 142-171, 180-212, 225-243, 252-263, 292-307, 342-355, 372-376, 387-408, 478-480, 508-519, 537-538, 565-598, 615-621, 645 |
| packages/canvod-grids/src/canvod/grids/analysis/per\_cell\_filtering.py         |      150 |      119 |     21% |56, 111-151, 179-225, 242, 265-279, 290, 313-323, 334, 360-365, 376, 402-409, 440-442, 465-477, 498-538, 554, 571 |
| packages/canvod-grids/src/canvod/grids/analysis/solar.py                        |      146 |      123 |     16% |83-100, 124-129, 135-149, 158-249, 254-269, 291-292, 316-317, 353-413, 442-445, 465-477, 490-491, 522-524, 554-558 |
| packages/canvod-grids/src/canvod/grids/analysis/spatial.py                      |       65 |       53 |     18% |80-94, 139-201, 239-270 |
| packages/canvod-grids/src/canvod/grids/analysis/temporal.py                     |      311 |      289 |      7% |105-128, 173-207, 264-325, 336-349, 368-442, 478-573, 613-706, 732-756, 793-864, 891-919, 946-993 |
| packages/canvod-grids/src/canvod/grids/analysis/weighting.py                    |      232 |      202 |     13% |73-77, 116-140, 168-191, 206-217, 233-239, 250-252, 263, 274-284, 300-317, 321-327, 340-378, 389-414, 435-465, 486-517, 524-525, 549-574, 589-596, 621-636, 641-646, 668, 687-689 |
| packages/canvod-grids/src/canvod/grids/core/\_\_init\_\_.py                     |        4 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/core/grid\_builder.py                    |       40 |        2 |     95% |  106, 150 |
| packages/canvod-grids/src/canvod/grids/core/grid\_data.py                       |      114 |        4 |     96% |146, 173, 180-181 |
| packages/canvod-grids/src/canvod/grids/core/grid\_types.py                      |        9 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/grids\_impl/\_\_init\_\_.py              |        8 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/grids\_impl/equal\_angle\_grid.py        |       35 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/grids\_impl/equal\_area\_grid.py         |       41 |        1 |     98% |       180 |
| packages/canvod-grids/src/canvod/grids/grids\_impl/equirectangular\_grid.py     |       28 |        2 |     93% |  109, 118 |
| packages/canvod-grids/src/canvod/grids/grids\_impl/fibonacci\_grid.py           |       60 |        3 |     95% |203-204, 212 |
| packages/canvod-grids/src/canvod/grids/grids\_impl/geodesic\_grid.py            |       90 |        2 |     98% |  147, 268 |
| packages/canvod-grids/src/canvod/grids/grids\_impl/healpix\_grid.py             |       46 |        5 |     89% |126, 134-135, 211, 247 |
| packages/canvod-grids/src/canvod/grids/grids\_impl/htm\_grid.py                 |       76 |        0 |    100% |           |
| packages/canvod-grids/src/canvod/grids/operations.py                            |      210 |       61 |     71% |214, 277-296, 303-323, 335-356, 420, 440, 446-448, 470 |
| packages/canvod-ops/src/canvod/ops/\_\_init\_\_.py                              |        8 |        0 |    100% |           |
| packages/canvod-ops/src/canvod/ops/base.py                                      |       26 |        0 |    100% |           |
| packages/canvod-ops/src/canvod/ops/files.py                                     |       73 |        4 |     95% |66, 146, 149-153 |
| packages/canvod-ops/src/canvod/ops/grid.py                                      |       58 |        3 |     95% |188, 199-200 |
| packages/canvod-ops/src/canvod/ops/pipeline.py                                  |       38 |        0 |    100% |           |
| packages/canvod-ops/src/canvod/ops/registry.py                                  |       24 |        3 |     88% | 33-35, 39 |
| packages/canvod-ops/src/canvod/ops/temporal.py                                  |      145 |        3 |     98% | 33, 56-57 |
| packages/canvod-preflight/src/canvod/preflight/\_\_init\_\_.py                  |       30 |        0 |    100% |           |
| packages/canvod-preflight/src/canvod/preflight/config\_models.py                |        2 |        0 |    100% |           |
| packages/canvod-preflight/src/canvod/preflight/convention.py                    |      131 |        0 |    100% |           |
| packages/canvod-preflight/src/canvod/preflight/mapping.py                       |        2 |        0 |    100% |           |
| packages/canvod-preflight/src/canvod/preflight/patterns.py                      |        2 |        0 |    100% |           |
| packages/canvod-preflight/src/canvod/preflight/validator.py                     |        2 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/\_\_init\_\_.py                      |       11 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/base.py                              |      170 |       38 |     78% |80, 85, 191-198, 224, 228-230, 234-245, 251-258, 265-267, 320, 402-404, 494, 561, 576 |
| packages/canvod-readers/src/canvod/readers/builder.py                           |       63 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/\_\_init\_\_.py          |        4 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/bands.py                 |      122 |       92 |     25% |   186-436 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/constants.py             |       13 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/constellations.py        |      114 |       13 |     89% |110-128, 590, 599, 767-769 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/exceptions.py            |       23 |        2 |     91% |   65, 173 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/glonass\_fdma.py         |       43 |        2 |     95% |   145-147 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/leap\_seconds.py         |       23 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/metadata.py              |       36 |        4 |     89% |351-352, 360, 363 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/models.py                |      268 |       36 |     87% |99-100, 102-103, 283-289, 498, 533, 535-539, 563-572, 689-694, 788-789, 797-800, 807-810, 817, 823-824, 858, 861, 864-872, 900 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/obs\_codes.py            |       60 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/satellite\_catalog.py    |      375 |       56 |     85% |317, 326-329, 333-338, 354-358, 378-379, 391-404, 409-424, 453, 552, 572, 674-675, 685, 755-761, 815, 835, 842, 852, 860, 876, 884, 900, 908, 924, 933 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/signals.py               |       29 |        1 |     97% |       141 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/utils.py                 |       14 |        2 |     86% |     32-33 |
| packages/canvod-readers/src/canvod/readers/gnss\_specs/validation\_constants.py |       40 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/matching/\_\_init\_\_.py             |        3 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/matching/dir\_matcher.py             |        7 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/matching/models.py                   |        7 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/nmea/\_\_init\_\_.py                 |        2 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/nmea/exceptions.py                   |       10 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/nmea/v4\_00.py                       |      402 |       47 |     88% |75-76, 210, 218, 230, 284-285, 295, 343, 351-352, 441-442, 446-448, 452-453, 523-524, 551, 555, 559, 563-567, 571, 575-579, 585, 619-620, 673-675, 769, 774-775, 833-834, 859-860 |
| packages/canvod-readers/src/canvod/readers/preprocessing.py                     |      199 |       12 |     94% |165, 169-177, 183, 295, 300-303, 307, 319, 390 |
| packages/canvod-readers/src/canvod/readers/rinex/\_\_init\_\_.py                |        4 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/rinex/nav.py                         |      153 |        7 |     95% |276, 286-287, 289, 338, 348, 360 |
| packages/canvod-readers/src/canvod/readers/rinex/v2\_11.py                      |      760 |      151 |     80% |190-193, 209, 223, 285-287, 357, 388-389, 406-410, 413, 436, 438-442, 448, 451-452, 460-462, 465, 481-482, 484-485, 501-504, 532, 535, 541-542, 565-567, 621-622, 772, 775, 783, 811, 815-829, 833-835, 839, 843-847, 906-911, 982-983, 987, 1024-1025, 1028-1029, 1117-1122, 1127-1132, 1154-1168, 1171-1173, 1222, 1226-1244, 1322, 1329, 1331, 1339, 1404, 1406, 1415, 1425-1426, 1453, 1548, 1599, 1619, 1625, 1628-1635, 1647-1663, 1682-1725, 1757, 1761, 1769-1771, 1777 |
| packages/canvod-readers/src/canvod/readers/rinex/v3\_04.py                      |      793 |      170 |     79% |107, 163, 169, 178, 185-186, 260, 396, 398-399, 415-416, 427-429, 509-510, 652-653, 676, 678, 680, 702, 704, 754-756, 797, 826-827, 856, 861, 873-874, 903-905, 915, 919, 927-928, 1013-1016, 1037, 1046, 1089, 1101-1106, 1118-1120, 1132, 1144-1148, 1214-1215, 1253-1254, 1277-1279, 1283-1286, 1300, 1316, 1330-1335, 1372, 1381-1385, 1413-1416, 1435-1445, 1464-1465, 1509, 1513, 1520, 1549, 1552, 1592-1593, 1596-1597, 1605-1606, 1608-1610, 1642-1659, 1716, 1806, 1839, 1891-1892, 1897-1898, 1913, 1916, 1919, 1926, 1930, 1934, 1942, 1949, 1952-1955, 1957, 1959-1962, 1965-1966, 2028, 2047, 2073-2074, 2102-2107, 2197-2204, 2251-2277, 2342-2343 |
| packages/canvod-readers/src/canvod/readers/rinex/v3\_05\_stripped.py            |       26 |       12 |     54% |51-61, 65, 77-79 |
| packages/canvod-readers/src/canvod/readers/sbf/\_\_init\_\_.py                  |        3 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/sbf/\_blocks.py                      |       42 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/sbf/\_registry.py                    |       41 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/sbf/\_scaling.py                     |       70 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/sbf/models.py                        |       46 |        0 |    100% |           |
| packages/canvod-readers/src/canvod/readers/sbf/reader.py                        |      528 |      199 |     62% |85-86, 183-184, 238, 241, 335, 339-340, 1064-1076, 1099-1119, 1142, 1151-1152, 1156, 1160, 1452, 1501, 1544-1546, 1563-1568, 1579, 1592, 1613-1615, 1657, 1679-1717, 1811-1820, 1930-1933, 1950-1969, 1979, 1995-2001, 2006, 2038-2211, 2266 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/\_\_init\_\_.py       |       16 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/amend.py              |       98 |       10 |     90% |71-72, 135-136, 145-149, 172-173, 261-266 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/catalog.py            |      319 |       23 |     93% |164, 341-343, 370-371, 395-396, 401-404, 623-625, 673-674, 739-741, 754-755, 778 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/collectors.py         |      193 |       12 |     94% |86-87, 120-122, 195-196, 277, 404-405, 567-568 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/content.py            |      239 |       10 |     96% |165, 179-180, 245-246, 421, 425, 682, 694-699 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/figures.py            |      111 |        1 |     99% |       279 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/icechunk\_logs.py     |       12 |        1 |     92% |        37 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/identity.py           |       50 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/inventory.py          |       54 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/io.py                 |      395 |       19 |     95% |126-127, 420, 526-529, 596-598, 623, 676-683, 720, 725-726, 813, 964-971 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/layout.py             |        9 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/location.py           |      189 |        2 |     99% |  120, 309 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/log\_book.py          |       67 |        4 |     94% |41-42, 119, 121 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/machine.py            |       45 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/migration.py          |      661 |       61 |     91% |295, 308-309, 351, 384, 430, 485-486, 589, 592-593, 618, 622-623, 627-629, 663, 667, 678-684, 687, 769-773, 776-777, 783-788, 801-802, 896, 925, 1061-1062, 1065-1069, 1206, 1300-1301, 1307-1311, 1354, 1393-1397, 1456-1457, 1467, 1470-1471, 1523, 1563-1567, 1612-1613, 1626, 1675-1680, 1685-1689, 1730 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/paths.py              |       26 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/schema.py             |      424 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/settings\_file.py     |       70 |        2 |     97% |   70, 153 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/show.py               |      299 |       52 |     83% |43-44, 55, 119, 146, 148, 172, 253-257, 259-263, 346-348, 351-353, 356, 361-362, 382-396, 457-458, 460-461, 481-482, 514-516, 546-553 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/snapshot.py           |      243 |        9 |     96% |150, 171-172, 418, 444-445, 600, 692, 695 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/status.py             |       57 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/summary.py            |      306 |       13 |     96% |79-80, 254-258, 260-264, 271-272, 355-359, 385-389, 432 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/summary\_state.py     |      216 |       22 |     90% |74, 136, 139, 175-179, 194-198, 205-209, 211, 249-251, 253, 277-278, 300-302, 336-338 |
| packages/canvod-store-metadata/src/canvod/store\_metadata/testing.py            |       57 |        0 |    100% |           |
| packages/canvod-store-metadata/src/canvod/store\_metadata/validate.py           |      115 |        7 |     94% |179, 226-227, 236, 238, 263, 315 |
| packages/canvod-store/src/canvod/store/\_\_init\_\_.py                          |       11 |        0 |    100% |           |
| packages/canvod-store/src/canvod/store/analysis\_storage.py                     |      337 |      295 |     12% |35-45, 85-86, 97, 132-175, 200-219, 223-227, 263-312, 342-389, 402-417, 421-425, 461-515, 537-557, 570-585, 589-593, 628-686, 711-730, 734-738, 756, 772-806, 833-846, 850, 857, 864, 871, 912-961, 994-1001, 1020-1025, 1031-1032, 1036, 1061-1081, 1103-1126 |
| packages/canvod-store/src/canvod/store/comparison.py                            |      246 |       13 |     95% |226, 251, 261, 312-313, 467-468, 496-501, 505-510, 624, 637 |
| packages/canvod-store/src/canvod/store/day\_blocks.py                           |      387 |       23 |     94% |175-176, 208-209, 228-229, 250-251, 287-291, 294-298, 335-339, 385, 550-551, 645-646, 948-952, 988-992 |
| packages/canvod-store/src/canvod/store/derived.py                               |       18 |        0 |    100% |           |
| packages/canvod-store/src/canvod/store/grid\_storage.py                         |      180 |       59 |     67% |104-105, 161-162, 215, 302, 367-372, 424-543 |
| packages/canvod-store/src/canvod/store/manager.py                               |      251 |      124 |     51% |73-74, 131, 163, 222-225, 251-261, 318, 337, 353, 369-372, 408-441, 465-471, 480-482, 516-540, 601-602, 611-613, 646-647, 702-780, 806-863, 873, 883-885, 904-912 |
| packages/canvod-store/src/canvod/store/migrate\_layout.py                       |      182 |       13 |     93% |194-196, 270-271, 304-305, 309-314, 318-322, 358-364, 440 |
| packages/canvod-store/src/canvod/store/prepare.py                               |      108 |       10 |     91% |182-183, 254-255, 262, 307-308, 315, 345-346 |
| packages/canvod-store/src/canvod/store/reader.py                                |        6 |        0 |    100% |           |
| packages/canvod-store/src/canvod/store/store.py                                 |     1363 |      136 |     90% |92, 95-113, 116, 119, 227, 261, 287, 436, 444-455, 472, 478, 499, 755, 882, 884, 915, 985-986, 1068, 1093, 1116, 1129-1131, 1158, 1227-1228, 1263, 1402, 1416, 1424, 1464, 1609-1636, 1773-1777, 1795-1797, 1825-1826, 1869-1873, 1944, 1991, 2026-2027, 2100-2101, 2227-2246, 2251, 2257, 2263, 2269, 2329-2330, 2509-2510, 2800, 2945-2952, 3129, 3165, 3245-3246, 3574, 3580-3581, 3620, 3747, 3880, 3947, 3956-3957, 4009-4011, 4017-4019, 4052-4060, 4247-4249, 4261-4274, 4574, 4770-4771, 4778, 4799-4800, 4816-4817, 4837-4843 |
| packages/canvod-store/src/canvod/store/testing.py                               |       18 |        1 |     94% |        63 |
| packages/canvod-store/src/canvod/store/time\_encoding.py                        |       58 |        2 |     97% |    59, 94 |
| packages/canvod-store/src/canvod/store/viewer.py                                |      293 |      199 |     32% |382, 387, 394-398, 404-405, 422-423, 428-459, 480-527, 544-580, 604-628, 641-681, 685-708, 723-783, 791-862, 896, 899-912, 930-931, 946-957, 963, 1008-1012, 1083-1088, 1097, 1138-1149, 1167-1169 |
| packages/canvod-store/src/canvod/store/zarr\_concurrency.py                     |       16 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/\_\_init\_\_.py                          |        2 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/\_meta.py                                |        2 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/logging/\_\_init\_\_.py                  |        3 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/logging/run\_context.py                  |       17 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/logging/stage\_timer.py                  |       58 |        1 |     98% |       178 |
| packages/canvod-utils/src/canvod/utils/plugins.py                               |       32 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/remote\_file.py                          |      178 |        3 |     98% |   421-423 |
| packages/canvod-utils/src/canvod/utils/testing.py                               |       68 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/tools/\_\_init\_\_.py                    |       10 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/tools/date\_utils.py                     |      105 |       16 |     85% |37, 44, 125, 155, 172, 174, 229, 249, 289-290, 331, 336, 348, 361, 392-393 |
| packages/canvod-utils/src/canvod/utils/tools/deprecation.py                     |       69 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/tools/fs.py                              |       23 |        2 |     91% |     43-45 |
| packages/canvod-utils/src/canvod/utils/tools/hashing.py                         |       13 |        0 |    100% |           |
| packages/canvod-utils/src/canvod/utils/tools/sanitize.py                        |       15 |        5 |     67% |     41-48 |
| packages/canvod-utils/src/canvod/utils/tools/validation.py                      |        7 |        5 |     29% |     29-33 |
| packages/canvod-utils/src/canvod/utils/tools/version.py                         |       29 |       14 |     52% |     64-83 |
| packages/canvod-utils/src/canvod/utils/tools/worker.py                          |       16 |       14 |     12% |     15-32 |
| packages/canvod-viz/src/canvod/viz/\_\_init\_\_.py                              |        7 |        0 |    100% |           |
| packages/canvod-viz/src/canvod/viz/hemisphere\_2d.py                            |      260 |      170 |     35% |37-39, 127-128, 136, 217, 228, 235-244, 271, 295-339, 349-386, 392-431, 437-475, 542, 588-589, 646-758 |
| packages/canvod-viz/src/canvod/viz/hemisphere\_3d.py                            |      392 |      138 |     65% |60-82, 201, 208, 270, 301-302, 344, 360-361, 395, 408, 413, 427-428, 458-507, 543, 556, 561, 582-583, 609-631, 677, 696, 699-700, 709, 712, 715-716, 726-743, 752, 755, 758-759, 881, 901, 905, 929-932, 1016, 1048-1053, 1094-1159, 1217-1228 |
| packages/canvod-viz/src/canvod/viz/styles.py                                    |      123 |        1 |     99% |       506 |
| packages/canvod-viz/src/canvod/viz/visualizer.py                                |       52 |        3 |     94% |246, 351-352 |
| packages/canvod-viz/src/canvod/viz/widgets/\_\_init\_\_.py                      |        7 |        3 |     57% |      8-13 |
| packages/canvod-viz/src/canvod/viz/widgets/hemisphere\_widgets.py               |       27 |        0 |    100% |           |
| packages/canvod-vod/src/canvod/vod/\_\_init\_\_.py                              |        4 |        0 |    100% |           |
| packages/canvod-vod/src/canvod/vod/calculator.py                                |       65 |        2 |     97% |    58, 80 |
| **TOTAL**                                                                       | **29653** | **6512** | **78%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/TUW-GEO/canvodpy/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/TUW-GEO/canvodpy/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/TUW-GEO/canvodpy/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/TUW-GEO/canvodpy/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FTUW-GEO%2Fcanvodpy%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/TUW-GEO/canvodpy/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.