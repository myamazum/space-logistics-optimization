# Gurobi and SCIP: recorded performance comparison (historical)

These results were recorded in 2025 at the commits listed below. They have not been reproduced for the current SLO version.

## Results

| Dataset (commit, date) | Solver | Original Rows | Original Vars (bin / general int / cont) | Post-Presolve Rows | Post-Presolve Vars | Row Reduction | Var Reduction | Presolve Time (s) | Total Solve Time (s) | Nodes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dataset_usecase1 (90973a5, 2025/09/18) | gurobi | 273,306 | 18,164 / 113,600 / 0 | 963 | 1,212 (binary) | 273,306 → 963 (−99.6%) | 131,764 → 1,212 (−99.1%) | 0.36 (0.32 + 0.04) | 0.46 | 1 |
| dataset_usecase1 (90973a5, 2025/09/18) | scip | 273,306 | 18,164 / 113,600 / 0 | 46,174 | 49,386 (13,410 bin / 35,976 int) | 273,306 → 46,174 (−83.1%) | 131,764 → 49,386 (−62.5%) | 29.43 | 37.01 | 1 |
| dataset_usecase2 (90973a5, 2025/09/18) | gurobi | 2,660,764 | 380,046 / 707,520 / 176,880 | 3,285 | 3,271 (binary) | 2,660,764 → 3,285 (−99.9%) | 1,264,446 → 3,271 (−99.7%) | 4.91 (4.79 + 0.12) | 5.75 | 1 |
| dataset_usecase2 (90973a5, 2025/09/18) | scip | 2,660,764 | 380,046 / 707,520 / 176,880 | 7,929 | 5,568 (binary) | 2,660,764 → 7,929 (−99.7%) | 1,264,446 → 5,568 (−99.6%) | 65.50 | 74.45 | 1 |
| dataset_Isaji (2a7f26a, 2025/08/30) | gurobi | 4,457 | 288 / 288 / 2,887 | 395 | 660 (80 bin / 88 int / 492 cont) | 4,457 → 395 (−91.1%) | 3,463 → 660 (−80.9%) | 0.02 | 0.17 | 1 |
| dataset_Isaji (2a7f26a, 2025/08/30) | scip | 4,457 | 288 / 288 / 2,887 | 768 | 572 (77 bin / 71 int / 424 cont) | 4,457 → 768 (−82.8%) | 3,463 → 572 (−83.5%) | 0.09 (0.04 + 0.05) | 9.39 | 1 |

- Use Case 1: Gurobi reduces the model to 963 rows and 1,212 variables in presolve (0.36 s). SCIP retains 46,174 rows and 49,386 variables and spends 29.43 s of its 37.01 s total runtime in presolve.
- Use Case 2: The original model has 2,660,764 rows. Gurobi reduces it to 3,285 rows and solves it in 5.75 s. SCIP retains 7,929 rows and requires 74.45 s in total, including 65.50 s in presolve.
- In the Isaji case, the total runtimes are 0.17 s and 9.39 s for Gurobi and SCIP, respectively. Presolve takes 0.02 s and 0.09 s, respectively.
- Each recorded run processes one node in the branch-and-bound tree. In these runs, the observed differences in runtime coincide with differences in presolve and the sizes of the remaining models. The measurements do not establish a general performance ranking or isolate the causes of the runtime differences.

## History

### dataset_usecase1, oos-pyomo-pilot main commit 90973a5, 2025/09/18 

- gurobi
    ```
    Optimize a model with 273306 rows, 131764 columns and 537000 nonzeros
    Model fingerprint: 0x9a15d1c0
    Variable types: 0 continuous, 131764 integer (18164 binary)
    Coefficient statistics:
    Matrix range     [1e+00, 1e+06]
    Objective range  [5e+03, 2e+07]
    Bounds range     [1e+00, 1e+00]
    RHS range        [1e+00, 1e+06]
    Found heuristic solution: objective -0.0000000
    Presolve removed 269825 rows and 129292 columns
    Presolve time: 0.32s
    Presolved: 3481 rows, 2472 columns, 14560 nonzeros
    Variable types: 0 continuous, 2472 integer (2472 binary)
    Performing another presolve...
    Presolve removed 2518 rows and 1260 columns
    Presolve time: 0.04s

    Root relaxation: objective 1.260250e+08, 731 iterations, 0.01 seconds (0.01 work units)

        Nodes    |    Current Node    |     Objective Bounds      |     Work
    Expl Unexpl |  Obj  Depth IntInf | Incumbent    BestBd   Gap | It/Node Time

    *    0     0               0    1.260250e+08 1.2602e+08  0.00%     -    0s

    Explored 1 nodes (731 simplex iterations) in 0.46 seconds (0.35 work units)
    Thread count was 28 (of 28 available processors)

    Solution count 2: 1.26025e+08 -0

    Optimal solution found (tolerance 1.00e-04)
    Best objective 1.260250000000e+08, best bound 1.260250000000e+08, gap 0.0000%
    ```
- scip
    ```
    original problem has 131764 variables (18164 bin, 113600 int, 0 impl, 0 cont) and 273306 constraints
    ===
    presolving (14 rounds: 14 fast, 8 medium, 6 exhaustive):
    82378 deleted vars, 227140 deleted constraints, 12 added constraints, 128780 tightened bounds, 0 added holes, 4 changed sides, 1079 changed coefficients
    141480 implications, 24910 cliques
    presolved problem has 49386 variables (13410 bin, 35976 int, 0 impl, 0 cont) and 46174 constraints
    35976 constraints of type <varbound>
    2196 constraints of type <knapsack>
    1394 constraints of type <setppc>
    6600 constraints of type <linear>
        8 constraints of type <orbitope>
    transformed objective value is always integral (scale: 1000)
    Presolving Time: 29.43
    transformed 1/1 original solutions to the transformed problem space

    time | node  | left  |LP iter|LP it/n|mem/heur|mdpt |vars |cons |rows |cuts |sepa|confs|strbr|  dualbound   | primalbound  |  gap   | compl.
    *37.0s|     1 |     0 |  1552 |     - |    LP  |   0 |  49k|  46k|  46k|   0 |  0 |  11k|   0 | 1.260250e+08 | 1.260250e+08 |   0.00%| unknown
    37.0s|     1 |     0 |  1552 |     - |  1153M |   0 |  49k|  46k|  46k|   0 |  0 |  11k|   0 | 1.260250e+08 | 1.260250e+08 |   0.00%| unknown

    SCIP Status        : problem is solved [optimal solution found]
    Solving Time (sec) : 37.01
    Solving Nodes      : 1
    Primal Bound       : +1.26025000000000e+08 (2 solutions)
    Dual Bound         : +1.26025000000000e+08
    Gap                : 0.00 %
    ```

### dataset_usecase2, oos-pyomo-pilot main commit 90973a5, 2025/09/18 
- gurobi
    ```
    Optimize a model with 2660764 rows, 1264446 columns and 5141424 nonzeros
    Model fingerprint: 0x94ec04d5
    Variable types: 176880 continuous, 1087566 integer (380046 binary)
    Coefficient statistics:
    Matrix range     [1e+00, 1e+06]
    Objective range  [1e+04, 2e+07]
    Bounds range     [1e+00, 1e+00]
    RHS range        [1e+00, 1e+06]
    Found heuristic solution: objective -0.0000000
    Presolve removed 2649381 rows and 1254578 columns
    Presolve time: 4.79s
    Presolved: 11383 rows, 9868 columns, 37704 nonzeros
    Variable types: 0 continuous, 9868 integer (9868 binary)
    Performing another presolve...
    Presolve removed 8098 rows and 6597 columns
    Presolve time: 0.12s
    Found heuristic solution: objective 2.494800e+07

    Root simplex log...

    Iteration    Objective       Primal Inf.    Dual Inf.      Time
        0    5.3812000e+08   6.700000e+01   0.000000e+00      6s
        330    2.4429800e+08   0.000000e+00   0.000000e+00      6s

    Root relaxation: objective 2.442980e+08, 330 iterations, 0.01 seconds (0.01 work units)

        Nodes    |    Current Node    |     Objective Bounds      |     Work
    Expl Unexpl |  Obj  Depth IntInf | Incumbent    BestBd   Gap | It/Node Time

    *    0     0               0    2.442980e+08 2.4430e+08  0.00%     -    5s

    Explored 1 nodes (330 simplex iterations) in 5.75 seconds (4.30 work units)
    Thread count was 28 (of 28 available processors)

    Solution count 3: 2.44298e+08 2.4948e+07 -0

    Optimal solution found (tolerance 1.00e-04)
    Best objective 2.442980000000e+08, best bound 2.442980000000e+08, gap 0.0000%
    ```
- scip
    ```
    original problem has 1264446 variables (380046 bin, 707520 int, 0 impl, 176880 cont) and 2660764 constraints
    ===
    presolving (22 rounds: 22 fast, 12 medium, 7 exhaustive):
    1258878 deleted vars, 2667782 deleted constraints, 14947 added constraints, 970470 tightened bounds, 0 added holes, 25 changed sides, 3768 changed coefficients
    0 implications, 29129 cliques
    presolved problem has 5568 variables (5568 bin, 0 int, 0 impl, 0 cont) and 7929 constraints
    6039 constraints of type <setppc>
    1890 constraints of type <logicor>
    transformed objective value is always integral (scale: 1000)
    Presolving Time: 65.50
    transformed 1/1 original solutions to the transformed problem space

    time | node  | left  |LP iter|LP it/n|mem/heur|mdpt |vars |cons |rows |cuts |sepa|confs|strbr|  dualbound   | primalbound  |  gap   | compl.
    p74.0s|     1 |     0 |     0 |     - |  clique|   0 |5568 |7929 |7929 |   0 |  0 |   0 |   0 | 1.702781e+10 | 2.390720e+08 |7022.46%| unknown
    i74.3s|     1 |     0 |     0 |     - |  oneopt|   0 |5568 |7946 |7929 |   0 |  0 |  17 |   0 | 1.702781e+10 | 2.437910e+08 |6884.59%| unknown
    *74.4s|     1 |     0 |  2355 |     - |    LP  |   0 |5568 |7946 |7929 |   0 |  0 |  17 |   0 | 2.442980e+08 | 2.442980e+08 |   0.00%| unknown
    74.4s|     1 |     0 |  2355 |     - |  4863M |   0 |5568 |7946 |7929 |   0 |  0 |  17 |   0 | 2.442980e+08 | 2.442980e+08 |   0.00%| unknown

    SCIP Status        : problem is solved [optimal solution found]
    Solving Time (sec) : 74.45
    Solving Nodes      : 1
    Primal Bound       : +2.44298000000000e+08 (4 solutions)
    Dual Bound         : +2.44298000000000e+08
    Gap                : 0.00 %
    ```

### dataset_Isaji, space-logistics-optimization simplified 2a7f26a, 2025/08/30
- gurobi

    ```
    Optimize a model with 4457 rows, 3463 columns and 12539 nonzeros
    Model fingerprint: 0x62533b37
    Variable types: 2887 continuous, 576 integer (288 binary)
    Coefficient statistics:
    Matrix range     [1e-02, 3e+05]
    Objective range  [1e+00, 1e+00]
    Bounds range     [1e+00, 3e+05]
    RHS range        [1e+00, 3e+05]
    Presolve removed 4062 rows and 2803 columns
    Presolve time: 0.02s
    Presolved: 395 rows, 660 columns, 2546 nonzeros
    Variable types: 492 continuous, 168 integer (80 binary)

    Root relaxation: objective 3.608270e+05, 887 iterations, 0.02 seconds (0.02 work units)

        Nodes    |    Current Node    |     Objective Bounds      |     Work
    Expl Unexpl |  Obj  Depth IntInf | Incumbent    BestBd   Gap | It/Node Time

        0     0 360826.983    0   35          - 360826.983      -     -    0s
    H    0     0                    1041880.7418 360826.983  65.4%     -    0s
        0     0 476006.553    0   68 1041880.74 476006.553  54.3%     -    0s
    H    0     0                    853939.19083 476006.553  44.3%     -    0s
        0     0 476006.553    0   63 853939.191 476006.553  44.3%     -    0s
    H    0     0                    801008.19574 530345.232  33.8%     -    0s
    H    0     0                    777739.66985 530345.232  31.8%     -    0s
    H    0     0                    762050.04972 530345.232  30.4%     -    0s
        0     0 577822.162    0   71 762050.050 577822.162  24.2%     -    0s
    H    0     0                    738781.52382 617749.141  16.4%     -    0s
        0     0 617749.141    0   61 738781.524 617749.141  16.4%     -    0s
        0     0 617954.113    0   77 738781.524 617954.113  16.4%     -    0s
        0     0 617954.113    0   70 738781.524 617954.113  16.4%     -    0s
    H    0     0                    693429.43451 617954.113  10.9%     -    0s
        0     0 671884.833    0   49 693429.435 671884.833  3.11%     -    0s
    H    0     0                    671884.83272 671884.833  0.00%     -    0s
        0     0 671884.833    0   49 671884.833 671884.833  0.00%     -    0s

    Cutting planes:
    Cover: 2
    Implied bound: 11
    MIR: 20
    StrongCG: 1
    Flow cover: 28
    Flow path: 8
    Network: 1
    RLT: 2
    Relax-and-lift: 2

    Explored 1 nodes (2355 simplex iterations) in 0.17 seconds (0.10 work units)
    Thread count was 28 (of 28 available processors)

    Solution count 9: 671885 671885 693429 ... 1.04188e+06

    Optimal solution found (tolerance 1.00e-04)
    Best objective 6.718848327157e+05, best bound 6.718848327157e+05, gap 0.0000%
    ``` 
- scip
    ```
    original problem has 3463 variables (288 bin, 288 int, 0 impl, 2887 cont) and 4457 constraints

    solve problem
    =============
    dynamic symmetry handling statistics:
    orbitopal reduction:        1 components: 144x4
    orbital reduction:         no components
    lexicographic reduction:   no permutations
    handled 1 out of 1 symmetry components
    presolving (48 rounds: 48 fast, 3 medium, 2 exhaustive):
    2859 deleted vars, 4481 deleted constraints, 481 added constraints, 5552 tightened bounds, 0 added holes, 630 changed sides, 816 changed coefficients
    2616 implications, 112 cliques
    presolved problem has 604 variables (80 bin, 84 int, 0 impl, 440 cont) and 457 constraints
        144 constraints of type <varbound>
        16 constraints of type <knapsack>
        16 constraints of type <setppc>
        269 constraints of type <linear>
        12 constraints of type <logicor>
    Presolving Time: 0.04
    32 deleted vars, 16 deleted constraints, 3 added constraints, 13 tightened bounds, 0 added holes, 1 changed sides, 56 changed coefficients
    2616 implications, 100 cliques
    presolved problem has 572 variables (77 bin, 71 int, 0 impl, 424 cont) and 768 constraints
        181 constraints of type <varbound>
        13 constraints of type <knapsack>
        26 constraints of type <setppc>
        500 constraints of type <linear>
        42 constraints of type <logicor>
        6 constraints of type <bounddisjunction>
    Presolving Time: 0.05
    transformed 2/2 original solutions to the transformed problem space

    SCIP Status        : problem is solved [optimal solution found]
    Solving Time (sec) : 9.39
    Solving Nodes      : 1 (total of 2 nodes in 2 runs)
    Primal Bound       : +6.71884832715687e+05 (2 solutions)
    Dual Bound         : +6.71884832715687e+05
    Gap                : 0.00 %
    ```