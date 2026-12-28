# How changes are made

`main` is what families run. Nothing is written on it directly.

1. **Start a branch** from an up-to-date `main`, one for each piece of work:

   | Branch | For |
   |---|---|
   | `feature/subscriptions` | something new |
   | `fix/earned-minutes` | a repair |
   | `chore/branching` | tests, docs, tools |

2. **Work only on that branch.** Something else you notice gets its own branch.
   When a feature needs another one that is not merged yet, start from that branch and say so in the pull request.
3. **Test:** `python3 -m unittest discover tests`. GitHub runs the same on every push.
4. **Open a pull request.** Say what changes for children and for parents, and what was checked.
5. **Merge** after a look by the owner, with a **merge commit**. Squashing would make branches that build on this one conflict.
6. **Release** from `main`: raise `__version__` in `myvideos/__init__.py`, move the line in `ROADMAP.md` to Done, then install.
   Feature branches leave these alone, so that they do not get in each other's way.

Never commit databases, recordings, signing keys, passwords, family codes or server addresses.
The rules for every feature are at the end of the [roadmap](ROADMAP.md).
