"""Locust load test simulating ~200 concurrent students taking a quiz simultaneously.

Before running, create 200 load-test students (or pass LOAD_TEST_PASSWORD / LOAD_TEST_PREFIX):
    locust -f load_tests/locustfile.py --host=http://127.0.0.1:8000 --users 200 --spawn-rate 20 --run-time 2m --headless
"""
import os
import random
import threading

from locust import HttpUser, between, task

_counter_lock = threading.Lock()
_student_counter = 0

PREFIX = os.getenv("LOAD_TEST_PREFIX", "LOAD-2026-")
PASSWORD = os.getenv("LOAD_TEST_PASSWORD", "LoadTest@123")


def next_student_id() -> str:
    global _student_counter
    with _counter_lock:
        _student_counter += 1
        return f"{PREFIX}{_student_counter:04d}"


class ConcurrentStudentUser(HttpUser):
    wait_time = between(1.0, 3.0)

    def on_start(self):
        self.student_id = next_student_id()
        self.token = None
        self.attempt_id = None
        self.questions = []
        self.submitted = False
        self._login()

    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _login(self):
        with self.client.post(
            "/api/auth/student/login",
            json={"student_id": self.student_id, "password": PASSWORD},
            name="/api/auth/student/login",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                self.token = resp.json().get("access_token")
                resp.success()
            else:
                resp.failure(f"Login failed ({resp.status_code}) for {self.student_id}")

    @task(1)
    def take_quiz_flow(self):
        if not self.token or self.submitted:
            return

        # 1. Load student dashboard
        with self.client.get("/api/student/dashboard", headers=self._headers(), name="/api/student/dashboard", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"Dashboard failed: {resp.status_code}")
                return
            data = resp.json()
            available = data.get("available_quizzes", [])
            if not available:
                resp.success()
                self.submitted = True
                return
            quiz_id = available[0]["id"]
            resp.success()

        # 2. Start or resume quiz
        with self.client.post(f"/api/student/quizzes/{quiz_id}/start", headers=self._headers(), name="/api/student/quizzes/[id]/start", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"Start failed: {resp.status_code}")
                return
            payload = resp.json()
            if payload.get("already_submitted"):
                self.submitted = True
                resp.success()
                return
            self.attempt_id = payload["attempt_id"]
            self.questions = payload.get("questions", [])
            resp.success()

        # 3. Auto-save answers one by one
        for q in self.questions:
            opts = q.get("options", [])
            if not opts:
                continue
            choice = random.choice(opts)["id"]
            with self.client.post(
                f"/api/student/attempts/{self.attempt_id}/answer",
                headers=self._headers(),
                json={"question_id": q["question_id"], "selected_option_id": choice},
                name="/api/student/attempts/[id]/answer",
                catch_response=True,
            ) as resp:
                if resp.status_code == 200:
                    resp.success()
                else:
                    resp.failure(f"Save answer failed: {resp.status_code}")

        # 4. Submit quiz
        with self.client.post(
            f"/api/student/attempts/{self.attempt_id}/submit",
            headers=self._headers(),
            name="/api/student/attempts/[id]/submit",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                self.submitted = True
                result_id = resp.json().get("result_id")
                resp.success()
                if result_id:
                    self.client.get(
                        f"/api/student/results/{result_id}",
                        headers=self._headers(),
                        name="/api/student/results/[id]",
                    )
            else:
                resp.failure(f"Submit failed: {resp.status_code}")
