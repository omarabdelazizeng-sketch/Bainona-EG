# -*- coding: utf-8 -*-
# bainona/transactions.py  --  Commit a Revit transaction and KNOW it committed.
# Author: Omar Abdelaziz
#
# Why this exists
# ---------------
# Transaction.Commit(), SubTransaction.Commit(), TransactionGroup.Assimilate()
# and TransactionGroup.Commit() RETURN a TransactionStatus. Revit can return
# RolledBack WITHOUT raising -- for example when the user cancels Revit's own
# error dialog during failure processing, or an error-level failure cannot be
# resolved. Code that ignores the return value then reports success for work
# that was undone. The 2026-11 audit found this in almost every tool.
#
# Usage
# -----
#     from bainona.transactions import commit, safe_rollback, CommitFailed
#
#     t = Transaction(doc, 'Rename views -- Bainona-EG')
#     try:
#         t.Start()
#         ...work...
#         commit(t)                 # raises CommitFailed unless Committed
#     except Exception as ex:
#         safe_rollback(t)          # only rolls back a still-open transaction
#         ...report ex (CommitFailed says Revit rolled it back)...
#
#     tg = TransactionGroup(doc, 'Batch -- Bainona-EG')
#     tg.Start(); ...; assimilate(tg)
#
# Never call these from inside a WPF ShowDialog() handler (CLAUDE.md rule).

try:
    from Autodesk.Revit.DB import TransactionStatus
except Exception:
    class TransactionStatus(object):
        Uninitialized = 0
        Started = 1
        Committed = 2
        RolledBack = 3
        Pending = 4


class CommitFailed(Exception):
    """Revit finished the transaction with a status other than Committed."""

    def __init__(self, name, status):
        self.name = name
        self.status = status
        Exception.__init__(
            self,
            u'Revit did not commit "{0}" (status: {1}). Nothing from this '
            u'step was saved to the model.'.format(name, status))


def _name(tx):
    try:
        return tx.GetName()
    except Exception:
        return u'transaction'


def _check(status, name):
    if status != TransactionStatus.Committed:
        raise CommitFailed(name, status)
    return status


def commit(tx, name=None):
    """Commit a Transaction / SubTransaction / TransactionGroup.
    Returns TransactionStatus.Committed, or raises CommitFailed."""
    return _check(tx.Commit(), name or _name(tx))


def assimilate(tg, name=None):
    """Assimilate a TransactionGroup (one undo entry).
    Returns TransactionStatus.Committed, or raises CommitFailed."""
    return _check(tg.Assimilate(), name or _name(tg))


def is_open(tx):
    """True while the transaction has started and not yet finished."""
    try:
        return tx.GetStatus() == TransactionStatus.Started
    except Exception:
        return False


def is_pending(tx):
    """True while Revit still waits for its own failure processing: the change is
    neither saved nor undone, and no further API work may start."""
    try:
        return tx.GetStatus() == TransactionStatus.Pending
    except Exception:
        return False


def safe_rollback(tx):
    """Roll back only a still-open transaction; never raises.
    Returns True if a rollback was performed."""
    if not is_open(tx):
        return False
    try:
        tx.RollBack()
        return True
    except Exception:
        return False
