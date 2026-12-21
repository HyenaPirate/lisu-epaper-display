import logging
from copy import deepcopy
from queue import Empty, Queue
from threading import Condition, Lock, Thread, current_thread, local
from typing import Any, Callable, TYPE_CHECKING
from concurrent.futures import Future, ThreadPoolExecutor

from .flag import Flag
from .state import State
from .action import Action

from .rule import Rule, RuleAction, _ANY_VALUE
from .rule_validator import RuleValidator

if TYPE_CHECKING:
    from storage.rule_store import RuleStore

logger = logging.getLogger(__name__)
_STOP = object()


class AppContext:
    START = Flag("app_start", type(None),
                 "Application event workers started and startup rules are available.")


class EventManager:
    def __init__(self):
        self._contexts: list[type] = [AppContext]
        self._states = {}
        self._subscribers: list[Callable[[str, str, Any], None]] = []
        self._rules: list[Rule] = []
        self._rule_store: RuleStore | None = None
        self._actions: dict[str, Action] = {}
        self._queue = Queue()
        self._lock = Lock()
        self._thread = None
        self._closed = False

        self._job_queue = Queue()
        self._rule_thread = None
        self._group_executors: dict[str, ThreadPoolExecutor] = {}
        self._action_worker = local()

        # Count events and jobs together, including events emitted by actions.
        self._idle = Condition(self._lock)
        self._pending = 0


    def flag(self, flag: Flag, value=None) -> bool:
        if not isinstance(flag, Flag):
            raise TypeError("Expected Flag")
        value = flag.validate(value)
        return self._submit("flag", flag.name, value)


    def update_state(self, state: State, value) -> bool:
        if not isinstance(state, State):
            raise TypeError("Expected State")
        value = state.validate(value)
        return self._submit("state", state.name, value)

    def clear_state(self, state: State) -> bool:
        """Remove an unavailable value in event queue order."""
        if not isinstance(state, State):
            raise TypeError("Expected State")
        return self._submit("clear_state", state.name, None)

    @staticmethod
    def _collect_definitions(contexts, definition_type):
        """Build a temporary name-to-definition mapping from context classes."""
        definitions = {}

        for context in contexts:
            for definition in vars(context).values():
                if not isinstance(definition, definition_type):
                    continue

                name = definition.name
                if not isinstance(name, str) or not name:
                    raise ValueError(f"{definition_type.__name__} requires a name")

                if name in definitions:
                    raise ValueError(
                        f"Duplicate {definition_type.__name__.lower()} name: {name}"
                    )

                definitions[name] = definition

        return definitions

    def register_context(self, context: type):
        if not isinstance(context, type):
            raise TypeError("Expected a context class")

        with self._lock:
            self._require_configuration_phase()

            if context in self._contexts:
                raise ValueError(f"Context already registered: {context.__name__}")

            contexts = (*self._contexts, context)
            self._collect_definitions(contexts, Flag)
            self._collect_definitions(contexts, State)
            self._contexts.append(context)

        logger.info("Registered context: %s", context.__name__)

    def get_flags(self) -> tuple[Flag, ...]:
        with self._lock:
            return tuple(self._collect_definitions(self._contexts, Flag).values())

    def get_state_definitions(self) -> tuple[State, ...]:
        with self._lock:
            return tuple(self._collect_definitions(self._contexts, State).values())


    def get_actions(self) -> tuple[Action, ...]:
        with self._lock:
            return tuple(self._actions.values())


    def get_remote_actions(self) -> tuple[Action, ...]:
        """Return actions explicitly opted in to remote access."""
        with self._lock:
            return tuple(
                action for action in self._actions.values()
                if action.remote_access is True
            )

    def get_action(self, name: str) -> Action:
        with self._lock:
            action = self._actions.get(name)

        if action is None:
            raise ValueError(f"Unknown action: {name}")

        return action

    def submit_action(self, name: str, /, **arguments) -> Future:
        """Validate and schedule an action without waiting for execution."""
        self.get_action(name).validate_arguments(arguments)
        result = Future()

        with self._lock:
            if self._thread is None or self._closed:
                raise RuntimeError("EventManager is not running")

            self._pending += 1
            self._queue.put(("action", name, (arguments, result)))

        return result

    def execute_action(self, name: str, /, **arguments) -> Any:
        """Schedule an external action and wait for its return value."""
        if self._is_worker():
            raise RuntimeError("Cannot wait for a scheduled action from a worker")

        return self.submit_action(name, **arguments).result()

    @staticmethod
    def _copy_rule(rule):
        # Preserve the identity of the omitted-trigger-value sentinel.
        return deepcopy(rule, {id(_ANY_VALUE): _ANY_VALUE})

    def get_rules(self) -> tuple[Rule, ...]:
        with self._lock:
            return tuple(self._copy_rule(rule) for rule in self._rules)

    def _rule_validator_locked(self):
        return RuleValidator(
            self._collect_definitions(self._contexts, Flag).values(),
            self._collect_definitions(self._contexts, State).values(),
            self._actions.values(),
        )

    def load_rules(self, store: "RuleStore") -> bool:
        """Load valid entries only; an unreadable file leaves active rules intact."""
        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager is closed")
            validator = self._rule_validator_locked()
            try:
                rules = store.load_rules(validate=validator.validate)
            except (OSError, ValueError, UnicodeError) as exc:
                logger.error("Failed to load rules: %s", exc)
                return False
            self._rules = rules
            self._rule_store = store
        logger.info("Active rules: %s", len(rules))
        return True

    def _commit_rules_locked(self, rules: list[Rule]):
        """Persist before publishing; caller holds _lock."""
        if self._rule_store is None:
            raise ValueError("Load a RuleStore before modifying rules")
        self._rule_store.save_rules(rules)
        self._rules = rules

    def replace_rules(self, rules):
        """Strict bulk replacement, retained for configuration compatibility."""
        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager is closed")
            validator = self._rule_validator_locked()
            validated = []
            names = set()
            for rule in rules:
                rule = validator.validate(self._copy_rule(rule), existing_names=names)
                validated.append(rule)
                names.add(rule.name)
            if self._rule_store is None:
                # Legacy in-memory configuration, before loading a store.
                self._rules = validated
            else:
                self._commit_rules_locked(validated)
        logger.info("Active rules: %s", len(validated))

    def edit_from_panel(self, original, replacement):
        """Detect a stale draft before mutating the existing rule store."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Event manager closed")
            rules = list(self._rules)
            if original is not None:
                index = self._rule_index_locked(original["name"])
                if rules[index].to_dict() != original:
                    raise ValueError("Rule changed on Pi. Reload first.")
                rules.pop(index)
            else:
                index = len(rules)
            if replacement is not None:
                candidate = self._rule_validator_locked().validate(
                    Rule.from_dict(replacement), existing_names={r.name for r in rules})
                rules.insert(index, candidate)
            elif original is None:
                raise ValueError("Choose a rule to delete")
            self._commit_rules_locked(rules)

    def add_rule(self, rule: Rule) -> bool:
        return self._change_rule(rule)

    def modify_rule(self, name: str, rule: Rule) -> bool:
        return self._change_rule(rule, old_name=name)

    def _rule_index_locked(self, name: str) -> int:
        for index, rule in enumerate(self._rules):
            if rule.name == name:
                return index
        raise ValueError(f"Unknown rule: {name!r}")

    def _change_rule(self, rule, *, old_name=None) -> bool:
        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager is closed")
            try:
                updated = list(self._rules)
                index = None if old_name is None else self._rule_index_locked(old_name)
                names = {current.name for i, current in enumerate(updated) if i != index}
                candidate = self._rule_validator_locked().validate(
                    self._copy_rule(rule), existing_names=names
                )
                if index is None:
                    updated.append(candidate)
                else:
                    updated[index] = candidate
                self._commit_rules_locked(updated)
            except (ValueError, TypeError, KeyError, OSError) as exc:
                logger.error("Rule change rejected: %s", exc)
                return False
        logger.info("Rule saved: %s", candidate.name)
        return True

    def remove_rule(self, name: str) -> bool:
        return self._change_rule_status(name, remove=True)

    def set_rule_enabled(self, name: str, enabled: bool) -> bool:
        if type(enabled) is not bool:
            logger.error("Rule enabled status must be a boolean")
            return False
        return self._change_rule_status(name, enabled=enabled)

    def _change_rule_status(self, name, *, remove=False, enabled=None) -> bool:
        """Change existing validated rules without revalidating definitions."""
        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager is closed")
            try:
                index = self._rule_index_locked(name)
                updated = list(self._rules)
                if remove:
                    del updated[index]
                else:
                    if updated[index].enabled == enabled:
                        return True
                    candidate = self._copy_rule(updated[index])
                    candidate.enabled = enabled
                    updated[index] = candidate
                self._commit_rules_locked(updated)
            except (ValueError, TypeError, KeyError, OSError) as exc:
                logger.error("Rule change rejected: %s", exc)
                return False
        logger.info("Rule %s: %s", "removed" if remove else "enabled" if enabled else "disabled", name)
        return True


    def _submit(self, kind: str, name: str, value: Any) -> bool:
        if not isinstance(name, str) or not name:
            raise ValueError("Name must be a nonempty string")

        with self._lock:
            if self._closed:
                return False
            self._pending += 1
            self._queue.put((kind, name, value))
            return True

    def get_state(self, state: State, default: Any = None) -> Any:
        if not isinstance(state, State):
            raise TypeError("Expected State")
        with self._lock:
            return self._states.get(state.name, default)

    def get_state_snapshot(self) -> dict[str, Any]:
        """Return a detached snapshot of processed, currently available states."""
        with self._lock:
            snapshot = dict(self._states)
        return deepcopy(snapshot)

    def subscribe(self, callback: Callable[[str, str, Any], None]) -> None:
        """Listen to processed flags, state updates and state removals.

        Callbacks run on the event worker, outside the manager lock. They must
        return quickly, treat values as read-only, and never wait for actions.
        Duplicate subscriptions are ignored.
        """
        if not callable(callback):
            raise TypeError("Expected a callable subscriber")

        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager is closed")
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[str, str, Any], None]) -> bool:
        """Remove a listener; an already captured notification may still run."""
        with self._lock:
            if callback not in self._subscribers:
                return False
            self._subscribers.remove(callback)
            return True

    def _notify_subscribers(self, kind: str, name: str, value: Any) -> None:
        with self._lock:
            subscribers = tuple(self._subscribers)

        for callback in subscribers:
            try:
                callback(kind, name, value)
            except Exception:
                logger.exception("Event subscriber failed for %s '%s'", kind, name)

    def register_action(self, action: Action):

        if not isinstance(action, Action):
            raise TypeError("Expected Action")

        if not isinstance(action.name, str) or not action.name:
            raise ValueError("Action requires a name")

        if not callable(action.function):
            raise ValueError("Action requires a callable function")

        with self._lock:
            self._require_configuration_phase()

            if action.name in self._actions:
                raise ValueError(
                    f"Action already registered: {action.name}"
                )

            self._actions[action.name] = action

        logger.info("Registered action: %s", action.name)

    def register_rule(self, rule: Rule):
        with self._lock:
            self._require_configuration_phase()
            candidate = self._rule_validator_locked().validate(
                self._copy_rule(rule),
                existing_names={current.name for current in self._rules},
            )
            self._rules.append(candidate)

    def _require_configuration_phase(self):
        if self._thread is not None or self._closed:
            raise RuntimeError("Configure EventManager before starting it")

    @staticmethod
    def _action_group(name: str) -> str:
        prefix, separator, _ = name.partition("_")
        return prefix if separator else "other"

    def start(self):
        with self._lock:
            if self._closed:
                raise RuntimeError("EventManager has been stopped")
            if self._thread is not None:
                return

            groups = {self._action_group(name) for name in self._actions}
            self._group_executors = {
                group: ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix=f"Action-{group}"
                )
                for group in groups
            }

            self._rule_thread = Thread(target=self._run_rules, name="RuleWorker")
            self._thread = Thread(target=self._run, name="EventManager")
            self._rule_thread.start()
            self._thread.start()

        # Queue once, outside the non-reentrant lock. Subsequent start() calls
        # return above. The main entry point has already loaded the rule store.
        self.flag(AppContext.START)

    def _is_worker(self) -> bool:
        thread = current_thread()
        return (
            thread is self._thread
            or thread is self._rule_thread
            or getattr(self._action_worker, "active", False)
        )

    def _finish_work(self):
        with self._idle:
            self._pending -= 1
            if self._pending == 0:
                self._idle.notify_all()

    def wait_idle(self):
        """Wait for all pending events, rules and external action jobs."""
        if self._is_worker():
            raise RuntimeError("Cannot wait for idle from a worker")

        with self._idle:
            if self._thread is None:
                raise RuntimeError("EventManager has not been started")
            self._idle.wait_for(lambda: self._pending == 0)

    def begin_shutdown(self):
        """Reject new work and cancel queued jobs; allow the claimed job to finish."""
        if self._is_worker():
            raise RuntimeError("Cannot stop EventManager from a worker")

        cancelled = []
        with self._lock:
            if self._closed:
                return
            self._closed = True

            if self._thread is not None and self._thread.ident is not None:
                self._queue.put(_STOP)
            else:
                # Initialization may have failed before the event worker started.
                while True:
                    try:
                        item = self._queue.get_nowait()
                    except Empty:
                        break
                    if item is not _STOP:
                        if item[0] == "action":
                            cancelled.append(item[2][1])
                        self._pending -= 1
                    self._queue.task_done()
                if self._pending == 0:
                    self._idle.notify_all()
                if self._rule_thread is not None and self._rule_thread.ident is not None:
                    self._job_queue.put(_STOP)

        for result in cancelled:
            result.cancel()

    def stop(self):
        """Wait for shutdown before hardware resources are released."""
        self.begin_shutdown()

        for thread in (self._thread, self._rule_thread):
            if thread is not None and thread.ident is not None:
                thread.join()

        for executor in self._group_executors.values():
            executor.shutdown(wait=True)

    def _run(self):
        while True:
            item = self._queue.get()

            try:
                if item is _STOP:
                    # No more event-triggered jobs can be added after this point.
                    self._job_queue.put(_STOP)
                    return

                kind, name, value = item

                with self._lock:
                    closed = self._closed
                if closed:
                    if kind == "action":
                        value[1].cancel()
                    continue

                if kind == "state":
                    with self._lock:
                        self._states[name] = value

                    self._notify_subscribers(kind, name, value)

                elif kind == "clear_state":
                    with self._lock:
                        self._states.pop(name, None)

                    self._notify_subscribers(kind, name, value)

                elif kind == "flag":
                    self._process_flag(name, value)
                    self._notify_subscribers(kind, name, value)

                elif kind == "action":
                    arguments, result = value
                    with self._lock:
                        accepted = self._enqueue_job_locked(
                            name, (RuleAction(name, arguments),), result
                        )
                    if not accepted:
                        result.cancel()

            except Exception as exc:
                if item is not _STOP and item[0] == "action":
                    result = item[2][1]
                    if result.set_running_or_notify_cancel():
                        result.set_exception(exc)
                logger.exception("Failed to process event queue item")

            finally:
                self._queue.task_done()
                if item is not _STOP:
                    self._finish_work()

    def _process_flag(self, name, value):

        logger.debug(
            "Processing flag: %s = %s",
            name,
            value
        )

        with self._lock:
            rules = tuple(self._rules)

        for rule in rules:

            if not rule.matches(name, value, self._states):
                continue

            with self._lock:
                accepted = self._enqueue_job_locked(rule.name, rule.actions)

            if accepted:
                logger.info("Rule triggered: %s", rule.name)

    def _enqueue_job_locked(self, name, actions, result=None):
        """Caller holds _lock. A result Future marks an external action."""
        if self._closed:
            return False
        self._pending += 1
        self._job_queue.put((name, tuple(actions), result))
        return True

    def _run_rules(self):
        while True:
            item = self._job_queue.get()

            try:
                if item is _STOP:
                    return

                name, actions, result = item

                # Claim the job under the same lock used by begin_shutdown.
                # A claimed job is allowed to finish; later jobs are discarded.
                with self._lock:
                    closed = self._closed
                    # A submitted Future may be cancelled before it is claimed.
                    claimed = not closed and (
                        result is None or result.set_running_or_notify_cancel()
                    )
                if not claimed:
                    if closed and result is not None:
                        result.cancel()
                    continue

                try:
                    value = self._execute_job(name, actions, result is not None)
                except Exception as exc:
                    if result is not None:
                        result.set_exception(exc)
                    else:
                        logger.exception("Rule '%s' failed", name)
                else:
                    if result is not None:
                        result.set_result(value)

            finally:
                self._job_queue.task_done()
                if item is not _STOP:
                    self._finish_work()

    def _execute_job(self, name, actions, external):
        groups = {}

        for action in actions:
            group = self._action_group(action.name)
            groups.setdefault(group, []).append(action)

        # Dispatch all groups before waiting for any of them.
        futures = [
            self._group_executors[group].submit(
                self._execute_group, name, group_actions, external
            )
            for group, group_actions in groups.items()
        ]

        # External jobs contain exactly one action; preserve its return value.
        results = [future.result() for future in futures]
        return results[0] if external else None

    def _execute_group(self, job_name, actions, external):
        self._action_worker.active = True
        try:
            result = None
            for action in actions:
                try:
                    logger.debug(
                        "Executing action '%s' from job '%s'",
                        action.name, job_name
                    )
                    result = self.get_action(action.name).execute(action.arguments)
                except Exception:
                    if external:
                        raise
                    logger.exception(
                        "Rule '%s': action '%s' failed",
                        job_name, action.name
                    )
            return result
        finally:
            self._action_worker.active = False

# Construct the shared instance without starting a thread or reading files.
events = EventManager()
