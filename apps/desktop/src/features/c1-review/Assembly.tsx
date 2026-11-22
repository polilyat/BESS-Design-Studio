import { useEffect, useRef, useState } from 'react';
import { AmbientLight, BoxGeometry, BufferGeometry, Color, DirectionalLight, EdgesGeometry, Group, Line, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial, OrthographicCamera, Raycaster, Scene, SphereGeometry, Vector2, Vector3, WebGLRenderer, type Material, type Object3D } from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Box, C1Analysis, Point } from '../../shared/c1Review';

export function Assembly({analysis,selected,choose}:{analysis:C1Analysis;selected:string;choose:(id:string)=>void}) {
  const host=useRef<HTMLDivElement>(null);
  const [lift,setLift]=useState(0);
  const [issue,setIssue]=useState('');
  const selectRef=useRef(choose);
  const cameraPosition=useRef<Vector3|null>(null);
  const cameraTarget=useRef<Vector3|null>(null);
  const cameraZoom=useRef(1);
  const update=useRef<((active:string,offset:number)=>void)|null>(null);
  selectRef.current=choose;
  useEffect(()=>{
    const node=host.current;
    if(!node)return;
    let renderer:WebGLRenderer;
    try{renderer=new WebGLRenderer({antialias:true,alpha:false});}catch{setIssue('WebGL chưa sẵn sàng. Có thể xem hình chiếu XY hoặc YZ.');return;}
    setIssue('');const style=getComputedStyle(node);
    const color=(name:string)=>new Color(style.getPropertyValue(name).trim());
    const scene=new Scene();scene.background=color('--inset');
    const objects=new Group();scene.add(objects);
    const camera=new OrthographicCamera(-2500,2500,1800,-1800,10,45000);
    camera.up.set(0,0,1);camera.position.copy(cameraPosition.current??new Vector3(10100,-6100,7000));
    camera.zoom=cameraZoom.current;
    const controls=new OrbitControls(camera,renderer.domElement);
    controls.target.copy(cameraTarget.current??new Vector3(5780,1930,1410));controls.minZoom=.25;controls.maxZoom=8;
    controls.enableDamping=false;controls.update();
    scene.add(new AmbientLight(0xffffff,1.6));
    const lamp=new DirectionalLight(0xffffff,2.0);lamp.position.set(4000,-4600,7600);scene.add(lamp);
    const picks:Object3D[]=[];
    const vector=(p:Point)=>new Vector3(...p);
    function box(id:string,b:Box,fill:string,opacity:number){
      const mesh=new Mesh(new BoxGeometry(b.x1-b.x0,b.y1-b.y0,b.z1-b.z0),
        new MeshStandardMaterial({color:color(fill),transparent:opacity<1,opacity,depthWrite:opacity===1}));
      mesh.position.set((b.x0+b.x1)/2,(b.y0+b.y1)/2,(b.z0+b.z1)/2);
      mesh.userData={id,fill};
      mesh.add(new LineSegments(new EdgesGeometry(mesh.geometry),new LineBasicMaterial({color:color('--ink-soft')})));
      objects.add(mesh);picks.push(mesh);return mesh;
    }
    function line(points:Vector3[],role:string){objects.add(new Line(new BufferGeometry().setFromPoints(points),new LineBasicMaterial({color:color(role)})));}
    function point(id:string,p:Point,role:string){const m=new Mesh(new SphereGeometry(52,14,10),new MeshStandardMaterial({color:color(role)}));
      m.userData={id,fill:role};m.position.copy(vector(p));objects.add(m);picks.unshift(m);}
    box('rack-05',analysis.equipment['rack-05'],'--ink-soft',.14);
    const module=analysis.equipment['module-05'];
    const moduleMesh=box('module-05',module,'--raised',1);
    const guide=new Line(new BufferGeometry().setFromPoints([new Vector3(0,0,0),new Vector3(0,0,1)]),new LineBasicMaterial({color:color('--ink-soft')}));
    guide.position.set(moduleMesh.position.x,moduleMesh.position.y,module.z0);objects.add(guide);
    box('pcs',analysis.equipment.pcs,'--ink-soft',.6);
    for(const o of analysis.obstacles)for(const b of o.boxes){
      const cut={...b,x0:Math.max(b.x0,4360),x1:Math.min(b.x1,7580)};
      if(cut.x1>cut.x0)box(o.id,cut,'--ink-soft',.12);
    }
    line(analysis.route.vertices.map(vector),'--accent');
    for(const p of Object.values(analysis.ports))point(p.id,p.point,'--accent');
    for(const c of analysis.conflicts)point(c.objectId,c.point,'--danger');
    renderer.setPixelRatio(Math.min(devicePixelRatio,2));node.appendChild(renderer.domElement);
    const paint=()=>renderer.render(scene,camera);
    update.current=(active,offset)=>{
      moduleMesh.position.z=(module.z0+module.z1)/2+offset;
      guide.visible=offset>0;guide.scale.z=offset;
      for(const object of picks)if(object instanceof Mesh){
        const isActive=object.userData.id===active;
        object.material.color.copy(color(isActive?'--accent':object.userData.fill));
        if(object.geometry.type==='SphereGeometry')object.scale.setScalar(isActive?1.5:1);
      }
      paint();
    };
    function resize(){const w=node!.clientWidth,h=node!.clientHeight;if(!w||!h)return;const width=2100*w/h;
      camera.left=-width;camera.right=width;camera.top=2100;camera.bottom=-2100;camera.updateProjectionMatrix();renderer.setSize(w,h,false);paint();}
    const resizeObserver=new ResizeObserver(resize);resizeObserver.observe(node);resize();
    controls.addEventListener('change',paint);
    let down=new Vector2();
    function start(e:PointerEvent){down=new Vector2(e.clientX,e.clientY);}
    function pick(e:PointerEvent){if(down.distanceTo(new Vector2(e.clientX,e.clientY))>4)return;
      const bounds=renderer.domElement.getBoundingClientRect();const rc=new Raycaster();
      rc.setFromCamera(new Vector2((e.clientX-bounds.left)/bounds.width*2-1,1-(e.clientY-bounds.top)/bounds.height*2),camera);
      const hits=rc.intersectObjects(picks,false);const hit=hits.find(h=>h.object instanceof Mesh&&h.object.geometry.type==='SphereGeometry')??hits[0];
      if(hit)selectRef.current(hit.object.userData.id as string);}
    node.addEventListener('pointerdown',start);node.addEventListener('pointerup',pick);
    return ()=>{cameraPosition.current=camera.position.clone();cameraTarget.current=controls.target.clone();cameraZoom.current=camera.zoom;
      node.removeEventListener('pointerdown',start);node.removeEventListener('pointerup',pick);resizeObserver.disconnect();controls.dispose();
      objects.traverse(obj=>{const item=obj as Object3D&{geometry?:BufferGeometry;material?:Material|Material[]};item.geometry?.dispose();
        if(item.material)for(const material of Array.isArray(item.material)?item.material:[item.material])material.dispose();});
      update.current=null;renderer.dispose();renderer.forceContextLoss();renderer.domElement.remove();};
  },[analysis]);
  useEffect(()=>{update.current?.(selected,lift);},[analysis,selected,lift]);
  return <div><div ref={host} className="c1-assembly" aria-label="Mô hình 3D tuyến và hình bao thiết bị">{issue&&<p role="status">{issue}</p>}</div>
    <label className="c1-explode">Tách cụm hiển thị · {lift} mm<input aria-label="Tách cụm module khỏi Rack 05" type="range" min="0" max="1400" step="100" value={lift} onChange={e=>setLift(Number(e.target.value))}/></label></div>;
}
