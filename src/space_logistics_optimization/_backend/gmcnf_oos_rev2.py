"""
GMCNF-OOS (Pyomo Kernel) — Generalized Multi-Commodity Network Flow for On-Orbit Service

This module implements an OOS scheduling MILP inspired by:
  - autocoder/doc/gmcnf-oos-model-rev2.md (based on Sarton du Jonchay, 2022)

Scope and intent:
  - Captures core dynamic network MILP structure with per-arc commodity flows.
  - Adds OOS-specific binaries for service assignment/dispatch and calendar coupling.
  - Uses a modular, `pyomo.kernel`-based structure for defining indices, variables,
    constraints, and the objective.
  - Objective maximizes profit: revenues minus operating and penalty costs.

Notes:
  - All data are provided via a single Python dict `data = { 'sets': {...}, 'params': {...} }`.
"""
from __future__ import annotations
from typing import Any, Dict

from pyomo.kernel import block
from .model.objective_cls import Objective
from .model.constraints_cls import Constraints
from .model.indicies_cls import Indices
from .model.variables_cls import Variables

class OptModelBuilder:
    """
    Builds the GMCNF-OOS optimization model using a modular, kernel-based approach.
    It orchestrates the Indices, Variables, Constraints, and Objective classes.
    """
    def __init__(self, input_data: Dict[str, Any]) -> None:
        """
        Args:
            input_data: A dictionary containing 'sets' and 'params' for the model.
        """
        self.input_data = input_data
        self._comp_design = None
        # placeholder
        self.idx_name_dict: dict[str, list[str]] = {}

    def build_model(self) -> block:
        """
        Builds the optimization model by sequentially calling the component classes.

        Returns:
            A pyomo.kernel.block object representing the complete optimization model.
        """
        m: block = block()

        # The build process is sequential: indices -> variables -> constraints -> objective
        m = Indices(self).set_indices(m)
        m = Variables(self).set_variables(m)
        m = Constraints(self).set_constraints(m)
        m = Objective(self).set_objective(m)

        return m

def build_model(data: Dict[str, Any]) -> block:
    """
    Entry point for building the GMCNF-OOS model.
    This function instantiates the OptModelBuilder and uses it to construct the model.

    Args:
        data: A dictionary containing 'sets' and 'params' for the model.

    Returns:
        A pyomo.kernel.block object representing the complete optimization model.
    """
    builder = OptModelBuilder(input_data=data)
    model = builder.build_model()
    return model
