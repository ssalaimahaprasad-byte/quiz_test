// k6 load test script for ~200 concurrent students taking a quiz simultaneously.
// Run: k6 run -e BASE_URL=http://127.0.0.1:8000 load_tests/k6_load_test.js
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '20s', target: 50 },
    { duration: '30s', target: 200 },
    { duration: '60s', target: 200 },
    { duration: '20s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<1500'],
    http_req_failed: ['rate<0.02'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const PREFIX = __ENV.LOAD_TEST_PREFIX || 'LOAD-2026-';
const PASSWORD = __ENV.LOAD_TEST_PASSWORD || 'LoadTest@123';

export default function () {
  const padded = String(__VU).padStart(4, '0');
  const studentId = `${PREFIX}${padded}`;

  // 1. Login
  const loginRes = http.post(
    `${BASE_URL}/api/auth/student/login`,
    JSON.stringify({ student_id: studentId, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  check(loginRes, { 'login 200': (r) => r.status === 200 });
  if (loginRes.status !== 200) return;

  const token = loginRes.json('access_token');
  const authHeaders = {
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
  };

  // 2. Dashboard
  const dashRes = http.get(`${BASE_URL}/api/student/dashboard`, authHeaders);
  check(dashRes, { 'dashboard 200': (r) => r.status === 200 });
  const available = dashRes.json('available_quizzes') || [];
  if (available.length === 0) {
    sleep(2);
    return;
  }

  // 3. Start/Resume Quiz
  const startRes = http.post(`${BASE_URL}/api/student/quizzes/${available[0].id}/start`, '{}', authHeaders);
  check(startRes, { 'start 200': (r) => r.status === 200 });
  if (startRes.status !== 200 || startRes.json('already_submitted')) {
    sleep(2);
    return;
  }

  const attemptId = startRes.json('attempt_id');
  const questions = startRes.json('questions') || [];

  // 4. Save Answers
  for (const q of questions) {
    if (!q.options || q.options.length === 0) continue;
    const chosen = q.options[Math.floor(Math.random() * q.options.length)].id;
    const saveRes = http.post(
      `${BASE_URL}/api/student/attempts/${attemptId}/answer`,
      JSON.stringify({ question_id: q.question_id, selected_option_id: chosen }),
      authHeaders
    );
    check(saveRes, { 'answer saved': (r) => r.status === 200 });
    sleep(0.2);
  }

  // 5. Submit Quiz
  const subRes = http.post(`${BASE_URL}/api/student/attempts/${attemptId}/submit`, '{}', authHeaders);
  check(subRes, { 'submit 200': (r) => r.status === 200 });
  sleep(1);
}
