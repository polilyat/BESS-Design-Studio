"""A schematic-only BESS example for exercising electrical rules."""

from .models import Cable, Connection, Fixture, Part, Port


def bess_sample(study_id: str) -> Fixture:
    parts, ports = [], []
    for component, label, kind, x, terminals in (
        ("battery", "Pin BESS", "battery", 0, (("plus", "DC +", "dc", "positive", True),
                                              ("minus", "DC −", "dc", "negative", True))),
        ("pcs", "PCS", "pcs", 2, (("plus", "DC +", "dc", "positive", True),
                                ("minus", "DC −", "dc", "negative", True),
                                ("pe", "PE vỏ PCS", "pe", "none", True))),
        ("earth", "Thanh PE", "protective-earth-reference", 4, (("pe", "PE chính", "pe", "none", False),)),
        ("junction", "Nút DC+", "junction", 3, (("dc", "Nút DC+", "dc", "none", False),)),
        ("probe", "Cổng thử DC", "test-point", 5, (("dc", "Điểm đo", "dc", "none", False),
                                                 ("minus", "Cổng thử DC −", "dc", "negative", False))),
    ):
        position = [float(x), 0.0, 0.0]
        parts.append(Part(id=component, label=label, kind=kind, position=position, size=[0.6, 0.8, 0.4]))
        for suffix, name, domain, polarity, required in terminals:
            ports.append(Port(id=f"{component}-{suffix}", partId=component, label=name, domain=domain,
                              polarity=polarity, position=position, required=required))
    wires = [Connection(id=key, label=label, fromPortId=start, toPortId=end, domain=domain)
             for key, label, start, end, domain in (
                 ("dc-positive", "Dây DC dương", "battery-plus", "pcs-plus", "dc"),
                 ("dc-negative", "Dây DC âm", "battery-minus", "pcs-minus", "dc"),
                 ("dc-tap", "Dây đến nút DC+", "pcs-plus", "junction-dc", "dc"),
                 ("dc-test-branch", "Dây nhánh thử DC", "junction-dc", "probe-dc", "dc"),
                 ("pe-bond", "Dây PE vỏ PCS", "pcs-pe", "earth-pe", "pe"),
             )]
    return Fixture(studyId=study_id, title="BESS mẫu · Kiểm tra sơ đồ điện", parts=parts, ports=ports,
                   connections=wires, routes=[], cable=Cable(resistivityOhmM=1.68e-8, areaM2=1e-6,
                                                            contactResistanceOhm=0.0, currentA=0.0))
