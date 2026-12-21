import logging
import math
import threading
import time
from pathlib import Path

import bme280
import psutil
import smbus2

from config import BME_ADDRESS, CPU_TEMP_PATH
from settings import settings
from events import events
from events.contexts.sensor_context import SensorContext

logger = logging.getLogger(__name__)


class SensorManager:    

    def __init__(self):
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._lifecycle_lock = threading.Lock()
        self._worker = None
        self._stop_requested = False
        self._closed = False
        self._interval = self._validate_interval(settings.get("sensor_measure_interval"))
        self._bus = None
        self._calibration = None
        self._bme_available = False
        self._cache = {}
        # Shared baseline: psutil.cpu_percent(interval=None) keeps a
        # separate baseline per calling thread.
        self._cpu_times = None

        self._context = SensorContext(self)
        events.update_state(SensorContext.BME_AVAILABLE, False)
        events.update_state(SensorContext.WORKER_RUNNING, False)
        events.update_state(SensorContext.MEASURE_INTERVAL, self._interval)
        logger.info("Sensor Manager initialized.")

    @staticmethod
    def _validate_interval(interval: float) -> float:
        if isinstance(interval, bool) or not isinstance(interval, (int, float)):
            raise TypeError("Measurement interval must be a number")
        interval = float(interval)
        if not math.isfinite(interval) or interval <= 0:
            raise ValueError("Measurement interval must be finite and positive")
        return interval

    def _check_open(self):
        if self._closed:
            raise RuntimeError("SensorManager is closed")

    # ---------------------
    # WORKER LIFECYCLE
    # ---------------------

    def is_worker_running(self) -> bool:
        with self._lock:
            return self._worker is not None and self._worker.is_alive() and not self._stop_requested

    def start_worker(self) -> bool:
        with self._lifecycle_lock, self._condition:
            self._check_open()
            if self._worker is not None and self._worker.is_alive():
                return True
            self._stop_requested = False
            self._worker = threading.Thread(target=self._run, name="SensorWorker")
            try:
                self._worker.start()
            except BaseException:
                self._worker = None
                raise
            events.update_state(SensorContext.WORKER_RUNNING, True)
            logger.info("Sensor worker started.")
            return True

    def _stop_worker(self):
        # Caller holds lifecycle lock; never join while holding measurement lock.
        with self._condition:
            worker = self._worker
            if worker is None:
                return
            self._stop_requested = True
            self._condition.notify_all()
        worker.join()
        with self._condition:
            self._worker = None

    def stop_worker(self) -> bool:
        with self._lifecycle_lock:
            self._stop_worker()
        return True

    def set_measure_interval(self, interval: float) -> bool:
        interval = self._validate_interval(interval)
        with self._condition:
            self._check_open()
            if interval != self._interval:
                self._interval = interval
                events.update_state(SensorContext.MEASURE_INTERVAL, interval)
                self._condition.notify_all()
        return True

    def _run(self):
        try:
            with self._condition:
                last_read = None
                while not self._stop_requested:
                    if last_read is not None:
                        remaining = last_read + self._interval - time.monotonic()
                        if remaining > 0:
                            self._condition.wait(timeout=remaining)
                            continue
                    try:
                        self.read_all(force_new=True)
                    except Exception:
                        logger.exception("Unexpected background measurement error")
                    last_read = time.monotonic()
        finally:
            with self._condition:
                events.update_state(SensorContext.WORKER_RUNNING, False)
            logger.info("Sensor worker stopped.")

    # ---------------------
    # ENVIRONMENT
    # ---------------------

    def _disconnect_bme(self):
        bus, self._bus = self._bus, None
        self._calibration = None
        if bus is not None:
            try:
                bus.close()
            except OSError:
                logger.exception("BME280 bus cleanup failed")

    def _set_bme_available(self, available: bool):
        if self._bme_available != available:
            self._bme_available = available
            events.update_state(SensorContext.BME_AVAILABLE, available)

    def _publish_states(self, data, states):
        for key, state in states.items():
            value = data.get(key) if data is not None else None
            if value is None:
                events.clear_state(state)
            else:
                events.update_state(state, value)

    def _measure_environment(self):
        try:
            # Open lazily; retry on the next actual measurement after failure.
            if self._bus is None:
                self._bus = smbus2.SMBus(1)
                self._calibration = bme280.load_calibration_params(self._bus, BME_ADDRESS)
            data = bme280.sample(self._bus, BME_ADDRESS, self._calibration)
            result = {
                "temperature_c": round(float(data.temperature), 2),
                "humidity_percent": round(float(data.humidity), 2),
                "pressure_hpa": round(float(data.pressure), 2),
            }
        except (OSError, ValueError, ArithmeticError) as exc:
            logger.warning("BME280 read error: %s", exc)
            self._disconnect_bme()
            self._set_bme_available(False)
            self._publish_states(None, SensorContext.ENVIRONMENT_STATES)
            events.flag(SensorContext.ENVIRONMENT_READ_FAILED, str(exc))
            return None

        self._set_bme_available(True)
        self._publish_states(result, SensorContext.ENVIRONMENT_STATES)
        events.flag(SensorContext.ENVIRONMENT_READ, result.copy())
        return result

    # ---------------------
    # SYSTEM
    # ---------------------

    def _read_cpu_temperature(self):
        try:
            return round(int(CPU_TEMP_PATH.read_text().strip()) / 1000, 2)
        except (OSError, ValueError):
            return None

    def _read_cpu_usage(self):
        current = psutil.cpu_times()
        previous, self._cpu_times = self._cpu_times, current
        if previous is None:
            # No useful utilization percentage until two samples exist.
            return None
        # Linux guest time is already counted in user/nice time; iowait
        # is treated as non-busy time, as in psutil.cpu_percent().
        delta = {key: max(0.0, value - getattr(previous, key))
                 for key, value in current._asdict().items()}
        total = sum(delta.values()) - delta.get("guest", 0) - delta.get("guest_nice", 0)
        if total <= 0:
            return None
        busy = total - delta.get("idle", 0) - delta.get("iowait", 0)
        return round(max(0.0, min(100.0, 100.0 * busy / total)), 1)

    def _measure_system(self):
        try:
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            frequency = psutil.cpu_freq()
            result = {
                "cpu_temperature_c": self._read_cpu_temperature(),
                "cpu_usage_percent": self._read_cpu_usage(),
                "cpu_frequency_mhz": round(float(frequency.current), 1) if frequency else None,
                "ram_usage_percent": float(memory.percent),
                "disk_usage_percent": float(disk.percent),
                "uptime_seconds": int(time.time() - psutil.boot_time()),
            }
        except (OSError, psutil.Error, ValueError) as exc:
            logger.error("System read error: %s", exc)
            self._cpu_times = None
            self._publish_states(None, SensorContext.SYSTEM_STATES)
            events.flag(SensorContext.SYSTEM_READ_FAILED, str(exc))
            return None

        self._publish_states(result, SensorContext.SYSTEM_STATES)
        events.flag(SensorContext.SYSTEM_READ, result.copy())
        return result

    # ---------------------
    # PUBLIC READS / CACHE
    # ---------------------

    def _read(self, key, measure, force_new):
        # Caller holds the lock. A cached None is an unavailable result,
        # not a reason to repeatedly retry a failing sensor between polls.
        if self.is_worker_running() and not force_new and key in self._cache:
            value = self._cache[key]
            return value.copy() if value is not None else None, False
        value = measure()
        self._cache[key] = value
        return value.copy() if value is not None else None, True

    def read_environment(self, force_new: bool = False) -> dict | None:
        with self._lock:
            self._check_open()
            result, _ = self._read("environment", self._measure_environment, force_new)
            return result

    def read_system(self, force_new: bool = False) -> dict | None:
        with self._lock:
            self._check_open()
            result, _ = self._read("system", self._measure_system, force_new)
            return result

    def read_all(self, force_new: bool = False) -> dict:
        with self._lock:
            self._check_open()
            environment, fresh_env = self._read("environment", self._measure_environment, force_new)
            system, fresh_sys = self._read("system", self._measure_system, force_new)
            result = {"environment": environment, "system": system}
            if fresh_env or fresh_sys:
                # Combined collection completed, even if a component is unavailable.
                events.flag(SensorContext.ALL_READ, {
                    key: value.copy() if value is not None else None
                    for key, value in result.items()
                })
            return result

    # ---------------------
    # CLEANUP
    # ---------------------

    def close(self):
        with self._lifecycle_lock:
            self._stop_worker()
            with self._lock:
                if self._closed:
                    return
                self._closed = True
                self._disconnect_bme()
                self._set_bme_available(False)
                self._publish_states(None, SensorContext.ENVIRONMENT_STATES)
                self._publish_states(None, SensorContext.SYSTEM_STATES)
                self._cache.clear()
        logger.info("Sensor Manager closed.")
