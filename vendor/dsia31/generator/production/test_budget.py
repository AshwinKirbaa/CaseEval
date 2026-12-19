"""Persistent spending guard shared by OpenAI development calls."""

import sqlite3
import hashlib
import json
from contextlib import closing

MODEL = 'gpt-6.1-terra'
CAP_MICRODOLLARS = 5_000_000
MAX_OUTPUT_TOKENS = 2000
CONTEXT_TOKENS = 1_050_000
# Reserve at the documented long-input rates, without assuming discounts.
RESERVATION = CONTEXT_TOKENS * 2 + MAX_OUTPUT_TOKENS * 8
TRANSCRIPTION_RESERVATION = 2_000  # $0.002, above 15 seconds at $0.0045/minute.


def run_capped(ledger, cap, reservation, request, estimate):
    with closing(sqlite3.connect(ledger)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, reserved INTEGER NOT NULL)')
            used = db.execute('SELECT COALESCE(SUM(reserved), 0) FROM attempts').fetchone()[0]
            if used + reservation > cap:
                raise RuntimeError('OpenAI development spending cap would be exceeded')
            attempt = db.execute('INSERT INTO attempts(reserved) VALUES (?)', (reservation,)).lastrowid
        # Keep the reservation after failures or when billing usage is unavailable.
        result = request()
        cost = estimate(result.get('usage') or {})
        if type(cost) is int and 0 <= cost <= reservation:
            with db:
                db.execute('UPDATE attempts SET reserved = ? WHERE id = ?', (cost, attempt))
        return result


class ReleaseReviewBudget:
    """Meter direct OpenAI text audits and cache only their complete responses."""

    CAP = 4_500_000
    VERSION = 'semantic-audit-v1'

    def __init__(self, reviewer, ledger, cap=None):
        self.reviewer, self.ledger = reviewer, ledger
        self.cap = self.CAP if cap is None else cap
        if reviewer.model != MODEL:
            raise ValueError('Release audit pricing is configured only for the pinned reviewer')

    def __call__(self, context, timeout, *, repeat=False):
        # Text input plus a conservative allowance for fixed instructions, message
        # framing, and the JSON schema. Long-context pricing is reserved throughout.
        input_bound = len(context.encode('utf-8')) + 16_384
        if input_bound > CONTEXT_TOKENS:
            raise RuntimeError('Release review input exceeds the priced context bound')
        reserved = input_bound * 2 + MAX_OUTPUT_TOKENS * 8
        model = self.reviewer.model
        cache_key = [self.VERSION, model, context, repeat]
        if namespace := getattr(self.reviewer, 'cache_namespace', None):
            cache_key.append(namespace)
        digest = hashlib.sha256(json.dumps(cache_key).encode()).hexdigest()
        with closing(sqlite3.connect(self.ledger)) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, reserved INTEGER NOT NULL)')
                db.execute('CREATE TABLE IF NOT EXISTS release_calls (attempt INTEGER PRIMARY KEY, digest TEXT UNIQUE, '
                           'model TEXT, input_tokens INTEGER, output_tokens INTEGER, cost INTEGER, response TEXT)')
                cached = db.execute('SELECT response FROM release_calls WHERE digest = ?', (digest,)).fetchone()
                if cached:
                    if not cached[0]:
                        raise RuntimeError('Prior release review failed or has unknown usage')
                    return json.loads(cached[0])
                used = db.execute('SELECT COALESCE(SUM(reserved), 0) FROM attempts').fetchone()[0]
                if used + reserved > self.cap:
                    raise RuntimeError('Release audit would exceed the configured ledger cap')
                attempt = db.execute('INSERT INTO attempts(reserved) VALUES (?)', (reserved,)).lastrowid
                db.execute('INSERT INTO release_calls(attempt, digest, model) VALUES (?, ?, ?)', (attempt, digest, model))
            result = self.reviewer(context, timeout)
            usage = result.get('usage') or {}
            inputs, outputs = usage.get('input_tokens'), usage.get('output_tokens')
            if type(inputs) != int or type(outputs) != int or not (0 <= inputs <= input_bound and 0 <= outputs <= MAX_OUTPUT_TOKENS):
                raise RuntimeError('Release review usage could not be reconciled')
            cost = inputs + 5 * outputs if inputs <= 272_000 else 2 * inputs + 8 * outputs
            with db:
                db.execute('UPDATE attempts SET reserved = ? WHERE id = ?', (cost, attempt))
                db.execute('UPDATE release_calls SET input_tokens=?, output_tokens=?, cost=?, response=? WHERE attempt=?',
                           (inputs, outputs, cost, json.dumps(result), attempt))
        return result


class CappedTestProvider:
    def __init__(self, provider, ledger, cap=CAP_MICRODOLLARS):
        self.provider, self.ledger, self.cap = provider, ledger, cap

    def __call__(self, conversation, timeout):
        def estimate(usage):
            inputs, outputs = usage.get('input_tokens'), usage.get('output_tokens')
            if type(inputs) is int and type(outputs) is int and 0 <= inputs <= CONTEXT_TOKENS and 0 <= outputs <= MAX_OUTPUT_TOKENS:
                return (inputs + outputs * 5) if inputs <= 272_000 else (inputs * 2 + outputs * 8)

        return run_capped(self.ledger, self.cap, RESERVATION, lambda: self.provider(conversation, timeout), estimate)
