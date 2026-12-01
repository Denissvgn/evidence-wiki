#!/usr/bin/env python3
"""Starter scripts that no longer ship, and the digest of every version of each that shipped.

``evidence-wiki upgrade`` reads this table as data and never imports it. It removes
``scripts/<name>`` for a listed name only when the file's bytes match one of that name's
digests, and refuses the upgrade when a listed file matches none of them.

Generated from git history by ``tools/sync_retired_scripts.py``; do not edit by hand.
"""

RETIRED_SCRIPTS = {
    "_packet_vendor_services_change_selection.py": (
        "sha256:2a7073bf394accb6cdbeb6e1357e76b016c74acc1f2a86d46388730143333f61",
    ),
    "_packet_vendor_services_context_budget.py": (
        "sha256:329588df6632f424b89fc68c0d6c443b2e02e23d4f6e3cc8746a2e6747849f5d",
    ),
    "_packet_vendor_services_context_knowledge_contract.py": (
        "sha256:a333705f22c99ac9ef8d2717bd458b9b24e046d4f6a46a4a1af83588adb33549",
        "sha256:af77b84e0fc79a582aba3039d75e0eb56d77869cd295691f2833fcfe16f45447",
    ),
    "_packet_vendor_services_context_packet.py": (
        "sha256:8f020f29a18d2eff3041c427bc5d08f67845def2d5cdcb6c6aecff0461a33e3a",
        "sha256:c160dd91dca4893eb7bbf922d982fada8e95252bc40ed612f61600dd31c7b364",
    ),
    "_packet_vendor_services_context_service.py": (
        "sha256:231e9e9227022e8bb6f077828f84c0e47445d8882fb27ebabd05cbb9f6fc14ae",
        "sha256:5b3d06eacbc58c26f7a5c6d112609888f2b75f1d0e319642f812a6b735594793",
    ),
    "_packet_vendor_services_contracts.py": (
        "sha256:23ad210f43d391173c00ee8cee495e456a335e3c8ca657d4d8ed9fc0fdbac5ac",
        "sha256:c2afef833ff1e41513a4901369d04a1bbc6b6ab61706452687cf598bde65bfce",
    ),
    "_packet_vendor_services_documentation_queries.py": (
        "sha256:7f5869f23c17be620407ca8d00c374e8434b44cc985055ab9ab08aa4ddaf3099",
        "sha256:876ae8713ab0c40edfb6325ab43e2b3978685690af66cc8013cc1267a89d2759",
    ),
    "_packet_vendor_services_freshness_wording.py": (
        "sha256:76f5dc4d327df3aea694f6b351ed556d0ad605572b52a0cbaa37ec0b1248dec8",
    ),
    "_packet_vendor_services_implementation_evidence.py": (
        "sha256:601509e0c292869d052e1dfbd00bb28b79f21f2f625f1b9e968fdfe9db0ffc07",
    ),
    "_packet_vendor_services_knowledge_envelope.py": (
        "sha256:28dab08f67eb58cd5f205ed7e2ce24ec79aa3d5cf72e0ed64cba8e9f771cd8e4",
        "sha256:7a7f638b89a9fdc40480f3d66c916f5b082f627fff435548104fdd42ece238d1",
    ),
    "_packet_vendor_services_knowledge_evidence.py": (
        "sha256:4b8cf9ec68cd606613fbe6375ac7e97e2ee2f2ce006eda095669e553a49302a1",
        "sha256:d6085a3731a34c305be43434bb4630b34ee66ebfda1275a891eb017060aec215",
    ),
    "_packet_vendor_services_knowledge_freshness.py": (
        "sha256:4894c50595792aec01f011cf5c8c499be324fd2df9c8a0d34c8851f40e3c177e",
        "sha256:7731e21c1f1de6fe96647da8b30c657f68e9c513cb51ff02b9cd706dc87d890b",
    ),
    "_packet_vendor_services_knowledge_graph.py": (
        "sha256:9789c2e7ffb70765420a23e6bc9b6932e2fce05794dd237df48addb49f90bebf",
        "sha256:b6e1eefcce8368e5bceb726860b953ffc5eb2fa23b8248728d561abd493bf06d",
    ),
    "_packet_vendor_services_knowledge_model.py": (
        "sha256:78d81c924cdf7d2375ddfb890b4a71ef3c8df75e429221c3e6e61fcc9784d177",
        "sha256:c878896a7c01a83d532a0e633bfd083bf2af419b7cedc6938501f46c72af1aec",
    ),
    "_packet_vendor_services_maintenance_status.py": (
        "sha256:b896ff0cf6305ba1d356bd091bb22ecc5bd3f164d2dd1f79975c70719c4a57b1",
    ),
    "_packet_vendor_services_packet_field_policy.py": (
        "sha256:303cbb5063f872fedda1517c88888e45374ac4534aa5db34e31c6917955e9576",
    ),
    "_packet_vendor_services_python_implementation.py": (
        "sha256:c913222cc02aeaa694a9e7c55eecb36d166791c06d35475fbb1ae9b35b1df28a",
    ),
    "_packet_vendor_services_validation.py": (
        "sha256:07cd47039c70a6e677a48ad7959b3a2ca04e83691cd09318feb62b339a477702",
        "sha256:77c1aa08c799fcfcad0965b277ef5a88842ebbb0d3501701e638b4c51671c772",
    ),
    "_packet_vendor_services_wiki_media.py": (
        "sha256:8e16160e2768e97ec69b8dc2960d379b3d2cf12d579ee3032d09a36739d16ec8",
        "sha256:9c04c7961a6825c3e9d8bdfbab750655299788c87b10161a7b432e06437a9281",
    ),
    "_packet_vendor_services_wiki_surface.py": (
        "sha256:067ce00a71ceb35c9dadf524386497bc335af05c9cdcba6f3aa9b8a2de627c8f",
        "sha256:d55fb76972457ac947973454502d569f39a58615ce9d5cf0306b0bf9c9436ce0",
    ),
}
