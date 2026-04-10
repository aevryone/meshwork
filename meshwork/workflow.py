"""Workflow engine — decorator-based step sequencing with conditional branching."""

from __future__ import annotations

import concurrent.futures
import copy
import logging
import threading
import time
from typing import Any, Callable

from meshwork.models import WorkflowStepDef
from meshwork.types import AgentStatus, StepStatus

logger = logging.getLogger("meshwork")


class WorkflowError(Exception):
    pass


class Workflow:
    """Decorator-based workflow engine with dependency resolution, conditional
    branching, parallel execution, and automatic agent failure recovery.

    Steps are defined with the ``@wf.step()`` decorator and executed in
    topological order. Steps at the same dependency depth run in parallel
    using a thread pool. If a step fails, the engine attempts to find a
    replacement agent with matching capabilities.
    """

    def __init__(self, name: str, mesh: Any):
        self._name = name
        self._mesh = mesh
        self._steps: dict[str, WorkflowStepDef] = {}

    @property
    def name(self) -> str:
        return self._name

    @property
    def steps(self) -> dict[str, WorkflowStepDef]:
        return dict(self._steps)

    def step(
        self,
        name: str,
        agent: str = "",
        after: str | list[str] | None = None,
        condition: Callable | None = None,
        timeout: float = 300.0,
    ) -> Callable:
        def decorator(fn: Callable) -> Callable:
            self._steps[name] = WorkflowStepDef(
                name=name,
                agent=agent,
                handler=fn,
                after=after,
                condition=condition,
                timeout=timeout,
            )
            return fn
        return decorator

    def run(
        self,
        input_data: dict[str, Any] | None = None,
        timeout: float = 600.0,
        max_workers: int | None = None,
    ) -> dict[str, Any]:
        context = dict(input_data or {})
        context["_workflow"] = self._name
        context["_step_history"] = []
        context["_step_failures"] = []

        layers = self._resolve_layers()
        logger.info(
            "Workflow '%s' starting with %d layers, %d steps",
            self._name, len(layers), sum(len(l) for l in layers),
        )

        deadline = time.time() + timeout

        for layer in layers:
            if time.time() > deadline:
                raise WorkflowError(f"Workflow '{self._name}' timed out")

            if len(layer) == 1:
                self._run_single_step(layer[0], input_data or {}, context, deadline)
            else:
                self._run_parallel_steps(
                    layer, input_data or {}, context, deadline, max_workers,
                )

        logger.info("Workflow '%s' completed", self._name)
        return context

    def _run_single_step(
        self,
        step_name: str,
        input_data: dict[str, Any],
        context: dict[str, Any],
        deadline: float,
    ) -> None:
        step_def = self._steps[step_name]

        if step_def.condition and not step_def.condition(context):
            logger.info("Skipping step '%s': condition not met", step_name)
            context["_step_history"].append({"step": step_name, "status": "skipped"})
            return

        remaining = deadline - time.time()
        step_timeout = min(step_def.timeout, remaining)

        result = self._execute_step(step_def, input_data, context, step_timeout)
        context["_step_history"].append({"step": step_name, "status": "completed"})
        self._apply_result(result, step_def, context)

    def _run_parallel_steps(
        self,
        step_names: list[str],
        input_data: dict[str, Any],
        context: dict[str, Any],
        deadline: float,
        max_workers: int | None = None,
    ) -> None:
        # Each branch gets a shallow copy of context for isolation
        branch_contexts: dict[str, dict[str, Any]] = {}
        futures: dict[concurrent.futures.Future, str] = {}

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            for step_name in step_names:
                step_def = self._steps[step_name]

                if step_def.condition and not step_def.condition(context):
                    logger.info("Skipping step '%s': condition not met", step_name)
                    context["_step_history"].append({"step": step_name, "status": "skipped"})
                    continue

                branch_ctx = copy.deepcopy(context)
                branch_contexts[step_name] = branch_ctx

                remaining = deadline - time.time()
                step_timeout = min(step_def.timeout, remaining)

                fut = executor.submit(
                    self._execute_step, step_def, input_data, branch_ctx, step_timeout,
                )
                futures[fut] = step_name

            # Collect results and merge in declaration order
            results: dict[str, Any] = {}
            for fut in concurrent.futures.as_completed(futures):
                step_name = futures[fut]
                try:
                    results[step_name] = fut.result()
                except Exception:
                    # _execute_step already handles errors and raises WorkflowError
                    raise

        # Merge context updates in declaration order
        for step_name in step_names:
            if step_name in branch_contexts:
                branch_ctx = branch_contexts[step_name]
                # Propagate failures from branches
                context["_step_failures"].extend(
                    f for f in branch_ctx["_step_failures"]
                    if f not in context["_step_failures"]
                )

            if step_name in results:
                step_def = self._steps[step_name]
                context["_step_history"].append({"step": step_name, "status": "completed"})
                self._apply_result(results[step_name], step_def, context)

    def _apply_result(
        self,
        result: dict[str, Any] | None,
        step_def: WorkflowStepDef,
        context: dict[str, Any],
    ) -> None:
        if isinstance(result, dict):
            updates = result.get("context_updates", {})
            if updates:
                context.update(updates)
                for k, v in updates.items():
                    self._mesh.context.update(
                        f"{self._name}:{k}", v, updated_by=step_def.agent or step_def.name
                    )
            if "next" in result:
                context["_last_next"] = result["next"]

    def _execute_step(
        self,
        step_def: WorkflowStepDef,
        input_data: dict[str, Any],
        context: dict[str, Any],
        timeout: float,
        _retry: bool = False,
    ) -> dict[str, Any] | None:
        agent_name = step_def.agent
        handler = step_def.handler
        start_time = time.time()

        result_box: list[Any] = [None]
        error_box: list[Exception | None] = [None]

        # Give the handler a copy so a timed-out daemon thread can't corrupt
        # the live context after we've moved on.
        handler_ctx = copy.deepcopy(context)

        def run_handler():
            try:
                result_box[0] = handler(input_data, handler_ctx)
            except Exception as e:
                error_box[0] = e

        thread = threading.Thread(target=run_handler, daemon=True)
        thread.start()
        thread.join(timeout=timeout)

        if thread.is_alive():
            logger.warning(
                "Step '%s' timed out — orphaned daemon thread still running",
                step_def.name,
            )
            error_box[0] = TimeoutError(f"Step '{step_def.name}' timed out after {timeout}s")

        if error_box[0] is not None:
            logger.warning(
                "Step '%s' (agent=%s) failed: %s", step_def.name, agent_name, error_box[0]
            )
            context["_step_failures"].append({
                "step": step_def.name,
                "agent": agent_name,
                "error": str(error_box[0]),
            })

            if not _retry:
                replacement = self._find_replacement(step_def, agent_name)
                if replacement:
                    logger.info(
                        "Retrying step '%s' with agent '%s'", step_def.name, replacement.name
                    )
                    retry_def = copy.copy(step_def)
                    retry_def.agent = replacement.name
                    remaining = max(timeout - (time.time() - start_time), 1.0)
                    return self._execute_step(
                        retry_def, input_data, context, remaining, _retry=True,
                    )

            raise WorkflowError(
                f"Step '{step_def.name}' failed and no replacement agent available: {error_box[0]}"
            )

        return result_box[0]

    def _find_replacement(self, step_def: WorkflowStepDef, failed_agent: str) -> Any:
        if not step_def.agent:
            return None
        agent_obj = self._mesh.get_agent(step_def.agent)
        if agent_obj is None:
            capabilities = []
        else:
            capabilities = agent_obj.capabilities

        if not capabilities:
            return None

        for cap in capabilities:
            candidates = self._mesh.find_agents(cap)
            for c in candidates:
                if c.name != failed_agent and c.status != AgentStatus.OFFLINE:
                    return c
        return None

    def _resolve_order(self) -> list[str]:
        visited: set[str] = set()
        order: list[str] = []
        visiting: set[str] = set()

        def visit(name: str) -> None:
            if name in visited:
                return
            if name in visiting:
                raise WorkflowError(f"Circular dependency at step '{name}'")
            visiting.add(name)

            step_def = self._steps.get(name)
            if step_def is None:
                raise WorkflowError(f"Unknown step: '{name}'")

            for dep in step_def.dependencies():
                visit(dep)

            visiting.discard(name)
            visited.add(name)
            order.append(name)

        for name in self._steps:
            visit(name)

        return order

    def _resolve_layers(self) -> list[list[str]]:
        """Group steps into layers by dependency depth for parallel execution."""
        # Validate first (catches circular deps)
        self._resolve_order()

        depths: dict[str, int] = {}

        def depth(name: str) -> int:
            if name in depths:
                return depths[name]
            step_def = self._steps[name]
            deps = step_def.dependencies()
            if not deps:
                depths[name] = 0
            else:
                depths[name] = max(depth(d) for d in deps) + 1
            return depths[name]

        for name in self._steps:
            depth(name)

        # Group by depth
        max_depth = max(depths.values()) if depths else 0
        layers: list[list[str]] = []
        for d in range(max_depth + 1):
            layer = [name for name in self._steps if depths.get(name) == d]
            if layer:
                layers.append(layer)
        return layers
