"""Versioned, role-scoped decision loop for new live games."""

PILOT = "issues34"
TRIAL = "issues34.1"
OPTIONAL = "issues34.2"
VERSION = "agent34"
# The 3.4 decision protocol stays frozen for existing saves and experiments.
CURRENT = "agent35"
NATIVE = "agent38"
SUPPORTED = (PILOT, TRIAL, OPTIONAL, VERSION, CURRENT, NATIVE)
