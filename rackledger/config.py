import os

from oslo_config import cfg

OPTIONS = [
    cfg.StrOpt("database_url", default="sqlite:///rackledger.db", secret=True),
    cfg.StrOpt("tokens", default="{}", secret=True),
    cfg.StrOpt("secret_key", default="", secret=True),
    cfg.BoolOpt("demo", default=True),
    cfg.BoolOpt("secure_cookies", default=True),
    cfg.BoolOpt("keystone", default=False),
    cfg.IntOpt("rate_limit", default=120, min=1),
    cfg.StrOpt("public_url", default="https://rackledger.ahmershah.dev"),
    cfg.StrOpt("host", default="127.0.0.1", help="HTTP listening address"),
    cfg.IntOpt("port", default=8000),
    cfg.StrOpt("trusted_proxy", default="", help="IP address of the trusted reverse proxy"),
    cfg.IntOpt("trusted_proxy_count", default=1, min=1),
]


def list_opts():
    return [(None, OPTIONS)]


def load(args=()):
    conf = cfg.ConfigOpts()
    conf.register_opts(OPTIONS)
    conf(list(args), project="rackledger")
    for option in OPTIONS:
        value = os.environ.get("RACKLEDGER_" + option.name.upper())
        if value is not None:
            conf.set_override(option.name, option.type(value))
    return conf
