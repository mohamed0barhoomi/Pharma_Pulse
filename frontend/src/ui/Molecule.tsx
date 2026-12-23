import { Canvas, useFrame } from "@react-three/fiber";
import { Component, useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import * as THREE from "three";
import { fmt } from "../fmt";
import { useApp } from "../state";
import { PALETTE } from "./Chart";

type Atom = { key: string; value: number; share: number };
const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

class Safe extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? null : this.props.children; }
}

function Scene({ atoms, hover, setHover, onPick }: { atoms: Atom[]; hover: string | null; setHover: (k: string | null) => void; onPick: (k: string) => void }) {
  const group = useRef<THREE.Group>(null);
  const layout = useMemo(() => atoms.map((a, i) => {
    // atoms spread on a sphere (golden-angle spiral) around the nucleus; the bond is a cylinder turned towards the atom
    const n = atoms.length, y = n === 1 ? 0 : 1 - (2 * (i + 0.5)) / n, r = Math.sqrt(1 - y * y), phi = i * Math.PI * (3 - Math.sqrt(5));
    const pos = new THREE.Vector3(Math.cos(phi) * r, y * 0.8, Math.sin(phi) * r).multiplyScalar(2.25);
    const quat = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), pos.clone().normalize());
    return { ...a, pos, quat, len: pos.length(), radius: 0.24 + 0.62 * Math.sqrt(Math.max(a.share || 0, 0)), color: PALETTE[i % PALETTE.length] };
  }), [atoms]);
  useFrame((_, dt) => {
    if (group.current && !hover && !still()) group.current.rotation.y += dt * 0.22;
  });
  return (
    <>
      <ambientLight intensity={0.85} />
      <directionalLight position={[4, 6, 5]} intensity={1.7} />
      <directionalLight position={[-5, -2, -4]} intensity={0.5} color="#9fe8dc" />
      <group ref={group} rotation={[0.25, 0, 0.08]}>
        <mesh>
          <sphereGeometry args={[0.62, 48, 48]} />
          <meshPhysicalMaterial color="#0B3B47" roughness={0.25} metalness={0.15} clearcoat={1} clearcoatRoughness={0.2} />
        </mesh>
        {layout.map((a) => (
          <group key={a.key}>
            <mesh position={a.pos.clone().multiplyScalar(0.5)} quaternion={a.quat}>
              <cylinderGeometry args={[0.045, 0.045, a.len, 12]} />
              <meshStandardMaterial color="#B9CCD2" roughness={0.5} />
            </mesh>
            <mesh position={a.pos} scale={hover === a.key ? 1.12 : 1}
              onPointerOver={(e) => { e.stopPropagation(); setHover(a.key); document.body.style.cursor = "pointer"; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = ""; }}
              onClick={(e) => { e.stopPropagation(); document.body.style.cursor = ""; onPick(a.key); }}>
              <sphereGeometry args={[a.radius, 40, 40]} />
              <meshPhysicalMaterial color={a.color} roughness={0.28} metalness={0.05} clearcoat={0.9} clearcoatRoughness={0.25} emissive={a.color} emissiveIntensity={hover === a.key ? 0.35 : 0.06} />
            </mesh>
          </group>
        ))}
      </group>
    </>
  );
}

/** 3D picture of where revenue comes from: one atom per product family around the total. Also given as a plain list. */
export default function Molecule({ data, onPick }: { data: { total: number; atoms: Atom[] }; onPick: (key: string) => void }) {
  const { lang, name } = useApp();
  const [hover, setHover] = useState<string | null>(null);
  const [in3d, setIn3d] = useState(false);
  const tip = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  // the 3D scene was redrawn for ever, even scrolled out of view or in a hidden tab: now only while it can be seen
  const [seen, setSeen] = useState(true);
  useEffect(() => {
    const node = box.current;
    if (!node || !("IntersectionObserver" in window)) return;
    let on = true, shown = !document.hidden;
    const apply = () => setSeen(on && shown);
    const io = new IntersectionObserver((es) => { on = es[es.length - 1].isIntersecting; apply(); }, { rootMargin: "80px" });
    io.observe(node);
    const vis = () => { shown = !document.hidden; apply(); };
    document.addEventListener("visibilitychange", vis);
    return () => { io.disconnect(); document.removeEventListener("visibilitychange", vis); };
  }, []);
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    if (tip.current) { tip.current.style.left = `${e.clientX - r.left}px`; tip.current.style.top = `${e.clientY - r.top}px`; }
  };
  const hov = in3d ? data.atoms.find((a) => a.key === hover) : undefined;
  return (
    <div className="mol-wrap">
      <div className="mol-canvas" onPointerMove={move} ref={box}>
        <Safe>
          <Canvas camera={{ position: [0, 0.4, 7.2], fov: 42 }} dpr={[1, 1.75]} gl={{ antialias: true, alpha: true }} frameloop={seen ? "always" : "never"}>
            <Scene atoms={data.atoms} hover={hover} setHover={(k) => { setIn3d(k != null); setHover(k); }} onPick={onPick} />
          </Canvas>
        </Safe>
        <div className="mol-core"><b>{fmt(data.total, "money", lang)}</b></div>
        <div ref={tip} className={`mol-tip ${hov ? "on" : ""}`} role="status">{hov && <><b>{name(hov.key)}</b>{fmt(hov.value, "money", lang)} · {fmt(hov.share, "pct", lang)}</>}</div>
      </div>
      <ul className="mol-list">
        {data.atoms.map((a, i) => (
          <li key={a.key}>
            <button className={hover === a.key ? "on" : ""} onMouseEnter={() => { setIn3d(false); setHover(a.key); }} onMouseLeave={() => setHover(null)} onClick={() => onPick(a.key)}>
              <i style={{ background: PALETTE[i % PALETTE.length] }} /><span>{name(a.key)}</span><b>{fmt(a.share, "pct", lang)}</b>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
