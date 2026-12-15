"""Inference queries on the study planner network using Variable Elimination.

Main query (used by the decision step):
    P(ExamGrade, Stress | PriorMastery, Difficulty, DaysLeft, Schedule, Action)
Diagnostic query (used by daily re-planning):
    P(PriorMastery | SelfReport)
"""

from pgmpy.inference import VariableElimination

from planner.network import LEVELS, STATES, build_model


class Inference:
    def __init__(self, model=None, params=None):
        self.params = params
        self.model = model or build_model(params)
        self.engine = VariableElimination(self.model)
        self._belief_cache = {}
        self._joint_cache = {}

    def with_belief(self, belief):
        """An Inference whose PriorMastery prior is the given belief (cached by rounded value)."""
        key = tuple(round(belief[lvl], 3) for lvl in LEVELS)
        if key not in self._belief_cache:
            rounded = dict(zip(LEVELS, key))
            total = sum(rounded.values())
            rounded = {k: v / total for k, v in rounded.items()}
            self._belief_cache[key] = Inference(build_model(self.params, prior_belief=rounded), self.params)
        return self._belief_cache[key]

    def query(self, variable, **evidence):
        """Posterior of one variable as {state: probability}."""
        for var, state in evidence.items():
            if state not in STATES.get(var, []):
                raise ValueError(f"Invalid evidence {var}={state}")
        factor = self.engine.query([variable], evidence=evidence, show_progress=False)
        return dict(zip(factor.state_names[variable], factor.values.tolist()))

    def joint(self, variables, **evidence):
        """Joint posterior as a numpy array with axes in the order given (cached)."""
        key = (tuple(variables), tuple(sorted(evidence.items())))
        if key not in self._joint_cache:
            factor = self.engine.query(variables, evidence=evidence, joint=True, show_progress=False)
            axes = [factor.variables.index(v) for v in variables]
            self._joint_cache[key] = factor.values.transpose(axes)
        return self._joint_cache[key]

    def grade(self, **evidence):
        return self.query("ExamGrade", **evidence)

    def mastery(self, **evidence):
        return self.query("Mastery", **evidence)

    def stress(self, **evidence):
        return self.query("Stress", **evidence)


def expected_level(dist):
    """Mean of a Low/Med/High distribution on a 0-2 scale, for compact comparisons."""
    return sum(LEVELS.index(s) * p for s, p in dist.items())
