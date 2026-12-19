from oslo_policy import policy

RULES = [
    policy.RuleDefault("read", "role:admin or role:member or role:reader"),
    policy.RuleDefault("write", "role:admin or role:member"),
    policy.RuleDefault("admin", "role:admin"),
]


def enforcer(conf):
    instance = policy.Enforcer(conf, use_conf=False)
    instance.register_defaults(RULES)
    instance.set_rules(policy.Rules.from_dict({rule.name: rule.check_str for rule in RULES}))
    return instance
