"""Evidence provenance and verification trust engine (ava-evidence/1.0).

Standard library only.  The modules, in dependency order:

  manifest   the execution record: capture, canonical JSON, hashing
  validate   is the record complete, intact and consistent?
  trust      what may be claimed from it (categorical, never a percentage)
  store      a content-checked record store, import/export bundles
  repro      reproducibility packages and reproduction attempts
  ava_adapter  AVA run directories and replay evidence -> records

A SHA-256 in a record proves the artifact on disk is the artifact that was
recorded.  It does not prove who produced either; see SECURITY_REVIEW.md.
"""
from .manifest import SCHEMA, SUPPORTED_SCHEMAS  # noqa: F401

__all__ = ["SCHEMA", "SUPPORTED_SCHEMAS", "manifest", "validate", "trust",
           "store", "repro", "ava_adapter"]
