# Lee el STEP como una sola forma y exporta cada sólido en coordenadas de ensamble
import sys, os, json
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
r = STEPControl_Reader(); r.ReadFile(sys.argv[1]); r.TransferRoots(); shp = r.OneShape()
os.makedirs("step_parts", exist_ok=True)
ex = TopExp_Explorer(shp, TopAbs_SOLID); out = []
while ex.More():
    s = ex.Current()
    b = Bnd_Box(); BRepBndLib.Add_s(s, b); m0 = b.CornerMin(); m1 = b.CornerMax(); bb = [m0.X(), m0.Y(), m0.Z(), m1.X(), m1.Y(), m1.Z()]
    g = GProp_GProps(); BRepGProp.VolumeProperties_s(s, g); c = g.CentreOfMass()
    k = len(out) + 1
    BRepMesh_IncrementalMesh(s, 0.6); StlAPI_Writer().Write(s, f"step_parts/{k:03d}.stl")
    out.append(dict(i=k, vol=g.Mass()/1000, bbox=list(bb), cg=[c.X(), c.Y(), c.Z()]))
    ex.Next()
json.dump(out, open("step_parts/index.json", "w"))
print(len(out), "sólidos")
