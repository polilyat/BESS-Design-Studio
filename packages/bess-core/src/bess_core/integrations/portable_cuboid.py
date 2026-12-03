"""Trilinear hexahedral FEM for the registered cuboid with uniform x-face loads."""

from itertools import product

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve


CORNERS = np.array(list(product((-1, 1), repeat=3)))
OFFSETS = (CORNERS + 1) // 2


def _element(spacing, material, elastic):
    if elastic:
        young = material["youngsModulusPa"]
        poisson = material["poissonRatio"]
        shear = young / (2 * (1 + poisson))
        lame = 2 * shear * poisson / (1 - 2 * poisson)
        constitutive = np.diag([2 * shear] * 3 + [shear] * 3)
        constitutive[:3, :3] += lame
    else:
        constitutive = np.eye(3) * material["conductivityWmK"]

    strains = []
    for point in product((-1 / np.sqrt(3), 1 / np.sqrt(3)), repeat=3):
        factors = 1 + CORNERS * point
        gradients = np.column_stack([
            CORNERS[:, j] * factors[:, (j + 1) % 3] * factors[:, (j + 2) % 3] / (4 * spacing[j])
            for j in range(3)
        ])
        if elastic:
            strain = np.zeros((6, 24))
            x, y, z = gradients.T
            strain[0, 0::3], strain[1, 1::3], strain[2, 2::3] = x, y, z
            strain[3, 0::3], strain[3, 1::3] = y, x
            strain[4, 1::3], strain[4, 2::3] = z, y
            strain[5, 0::3], strain[5, 2::3] = z, x
        else:
            strain = gradients.T
        strains.append(strain)
    stiffness = sum(strain.T @ constitutive @ strain for strain in strains) * np.prod(spacing) / 8
    return stiffness, [constitutive @ strain for strain in strains]


def solve(case, level):
    size = np.array(case["sizeM"])
    divisions = np.rint(size / (min(size) / level)).astype(int)
    dimensions = tuple(divisions + 1)
    spacing = size / divisions
    indices = np.arange(np.prod(dimensions)).reshape(dimensions)
    origins = np.indices(tuple(divisions)).reshape(3, -1).T
    elements = indices[tuple((origins[:, None, :] + OFFSETS).transpose(2, 0, 1))]
    request = case["request"]
    load = request["load"]
    elastic = request["analysis"] == "structuralStatic"
    components = 3 if elastic else 1
    dofs = (elements[:, :, None] * components + np.arange(components)).reshape(len(elements), -1)
    local, stress_operators = _element(spacing, request["material"], elastic)
    count = indices.size * components
    row = np.repeat(dofs, dofs.shape[1], axis=1).ravel()
    column = np.tile(dofs, (1, dofs.shape[1])).ravel()
    stiffness = coo_matrix((np.tile(local.ravel(), len(elements)), (row, column)), shape=(count, count)).tocsr()
    left, right = indices[0].ravel(), indices[-1].ravel()
    field = np.zeros(count)
    forces = np.zeros(count)
    if elastic:
        fixed = (left[:, None] * 3 + np.arange(3)).ravel()
        face_nodes = elements[origins[:, 0] == divisions[0] - 1][:, OFFSETS[:, 0] == 1]
        np.add.at(forces, 3 * face_nodes.ravel(), -load["pressurePa"] * spacing[1] * spacing[2] / 4)
    else:
        fixed = np.r_[left, right]
        field[left], field[right] = load["fixedTemperatureK"], load["loadedTemperatureK"]
    free = np.setdiff1d(np.arange(count), fixed)
    field[free] = spsolve(stiffness[free][:, free], (forces - stiffness @ field)[free])
    reactions = stiffness @ field - forces
    if elastic:
        peak_stress = 0
        for stress in stress_operators:
            sx, sy, sz, txy, tyz, tzx = stress @ field[dofs].T
            equivalent = np.sqrt(((sx-sy)**2 + (sy-sz)**2 + (sz-sx)**2) / 2 + 3*(txy**2 + tyz**2 + tzx**2))
            peak_stress = max(peak_stress, float(equivalent.max()))
        return {"nodes": indices.size, "maxDisplacementM": float(np.linalg.norm(field.reshape(-1, 3), axis=1).max()),
                "maxStressPa": peak_stress, "reactionForceN": reactions.reshape(-1, 3)[left].sum(axis=0).tolist()}
    midpoint = divisions / 2
    origin = np.floor(midpoint).astype(int)
    fraction = midpoint - origin
    weights = np.prod(np.where(OFFSETS, fraction, 1 - fraction), axis=1)
    return {"nodes": indices.size, "minTemperatureK": float(field.min()), "maxTemperatureK": float(field.max()),
            "midTemperatureK": float(weights @ field[indices[tuple((origin + OFFSETS).T)]]),
            "fixedFaceHeatW": -float(reactions[left].sum()), "loadedFaceHeatW": -float(reactions[right].sum())}
