# G8_TREE_ENTROPY root fan-out gate in Jac (Object-Spatial Programming).
# Mirrors gates/tree_entropy.py: a directory with more than max_fanout (15)
# direct children is an error.

edge Child: Dir --> Dir {}

node Dir {
    has path: str;
}

walker FanoutAudit {
    has max_fanout: int = 15;
    has findings: list[str] = [];
    has reports: list[list[str]] = [];

    can begin with Root entry {
        visit [-->[?:Dir]];
    }

    can check with Dir entry {
        kids: list[Dir] = [here ->:Child:->];
        if len(kids) > self.max_fanout {
            self.findings.append(f"AUDIT {here.path}: fanout {len(kids)} exceeds max {self.max_fanout}");
        }
        visit [here ->:Child:->];
    }

    can finish with Root exit {
        report self.findings;
    }
}

with entry:__main__ {
    repo = Dir(path="/repo");
    root ++> repo;

    src = Dir(path="/repo/src");
    tests = Dir(path="/repo/tests");
    repo +>:Child:+> src;
    repo +>:Child:+> tests;

    for i in range(16) {
        leaf = Dir(path=f"/repo/src/mod_{i}.py");
        src +>:Child:+> leaf;
    }

    for i in range(15) {
        leaf = Dir(path=f"/repo/tests/test_{i}.py");
        tests +>:Child:+> leaf;
    }

    res = root spawn FanoutAudit(max_fanout=15);
    print("reports:", res.reports);
}
