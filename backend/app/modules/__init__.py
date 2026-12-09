"""Role-based application modules.

* ``admin``    - manager and showroom-manager use cases
* ``advisor``  - advisor workspace use cases
* ``customer`` - public intake and the signed-in Customer Portal
* ``shared``   - code genuinely used by more than one role (identity, notifications)

Dependency rule: a role package may import ``shared`` and ``backend.app.core`` but never another
role package. ``shared`` never imports a role package. Enforced by
``tests/test_architecture/test_dependency_rules.py``.
"""
