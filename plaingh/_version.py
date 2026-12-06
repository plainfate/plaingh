"""Single source of truth for the version number.

Kept in its own tiny module on purpose: ``plaingh/__init__.py`` is not always
executed.  When a checkout directory happens to be named ``plaingh`` and the
current working directory is its parent, Python resolves ``plaingh`` as a
*namespace* package spanning both directories — ``__init__.py`` is skipped, but
submodules such as this one are still importable.  Importing the version from
here keeps ``python -m plaingh`` working in that situation.
"""

__version__ = "2.0.0"
