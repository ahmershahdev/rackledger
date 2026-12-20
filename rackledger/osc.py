API_NAME = "rackledger"
API_VERSION_OPTION = "os_rackledger_api_version"
API_VERSIONS = {"1": "rackledger.client.Client"}


def build_option_parser(parser):
    parser.add_argument("--os-rackledger-api-version", default="1", choices=["1"])
    return parser


def make_client(instance):
    from rackledger.client import Client

    return Client()
