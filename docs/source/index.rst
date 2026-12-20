RackLedger
==========

RackLedger preserves the deployment history of registered servers and verifies
event integrity using SHA-256 hash links.

Install
-------

Use Python 3.12 or newer. Clone the repository and run::

   python -m pip install -e .
   rackledger-serve

The local demo is available at http://localhost:8000. For PostgreSQL, set
RACKLEDGER_DATABASE_URL and run alembic upgrade head before starting.

Operate
-------

Generate a token with rackledger-manage token. Store the SHA-256 digest
in the server token mapping and keep the original token with the client.
Use rackledger-manage verify to inspect event chains. A failed integrity
check exits with status 1.

API
---

Use the X-Auth-Token header and
OpenStack-API-Version: rackledger 1.1. Lists accept a limit from 1 to 100
and return a next_marker when more items exist.

Deployment states
-----------------

Queued deployments can transition to running or cancelled. Running deployments
can transition to succeeded, failed or cancelled. Terminal deployments cannot
transition again. A step is recorded only while a deployment is running.
Durations are integer milliseconds.

Integrations
------------

The management command imports Ironic node history using microversion 1.78.
The original records are available through the server's ironic-history API.
The shell emitter and Ansible callback submit stable producer event identifiers.
Failed deployments enqueue signed webhook notifications.

Retention
---------

The archive command moves completed event chains to an archive table in
bounded batches. It verifies each chain before and after copying, inside the
same transaction, before deleting the source events. Archived events remain
available through the API and verify command.

.. automodule:: rackledger.client
   :members:

HTTP endpoint reference
-----------------------

.. automodule:: rackledger.api
   :members: discovery, servers, deployments, history, ironic_history, deployment, events, steps, verification, failures, step_timing, metrics

Microversion history
--------------------

* 1.0: servers, deployments, steps, events, failure groups and verification.
* 1.1: adds event_count and head_hash to deployment responses.
