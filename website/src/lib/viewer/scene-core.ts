import {
  ACESFilmicToneMapping,
  Box3,
  ClampToEdgeWrapping,
  Color,
  DirectionalLight,
  DoubleSide,
  Group,
  LinearFilter,
  LinearMipMapLinearFilter,
  LinearMipmapLinearFilter,
  MathUtils,
  Matrix4,
  Mesh,
  MeshDepthMaterial,
  MeshStandardMaterial,
  OrthographicCamera,
  PerspectiveCamera,
  PlaneGeometry,
  PMREMGenerator,
  Quaternion,
  RedFormat,
  Scene,
  ShaderMaterial,
  SkinnedMesh,
  Sphere,
  SRGBColorSpace,
  Texture,
  Vector3,
  WebGLRenderer,
  WebGLRenderTarget,
  type Bone,
  type Material,
  type Object3D,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import {
  GLTFLoader,
  type GLTFParser,
} from "three/examples/jsm/loaders/GLTFLoader.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { FullScreenQuad } from "three/examples/jsm/postprocessing/Pass.js";

export const MODEL_LAYER = 1;
const ANISOTROPY = 8;
const MID_GRAY = 0.214;
const CLAY_COLOR = "#a29c94";
const CLAY_ROUGHNESS = 0.78;
const DETAIL_PROGRAM_KEY = "modeling-3d-detail";

export const BACKDROP = (() => {
  const top = "#e7ecf1";
  const base = new Color(top);
  const bottom = `#${base.lerp(new Color("#495769"), 0.28).getHexString()}`;
  return { top, bottom };
})();

export const SCENE_COLORS = {
  canvas: "#e7ecf1",
  gridCell: `#${new Color("#e7ecf1").lerp(new Color("#7f8994"), 0.2).getHexString()}`,
  gridSection: `#${new Color("#e7ecf1").lerp(new Color("#7f8994"), 0.5).getHexString()}`,
  accentInk: "#1565b0",
  ink: "#12161c",
  shadow: "#12161c",
};

export type Motion =
  | {
      kind: "slide" | "hinge" | "spin";
      part: Object3D;
      axis: Vector3;
      range: [number, number];
    }
  | { kind: "hide"; part: Object3D }
  | { kind: "swap"; part: Object3D; group: string };

export type Pose = Record<string, number | boolean | string>;

export interface Rig {
  motions: Motion[];
  markers: Object3D[];
  rest: Map<
    Object3D,
    {
      position: Vector3;
      quaternion: Quaternion;
      scale: Vector3;
      visible: boolean;
    }
  >;
}

export interface DetailAsset {
  texture: Texture;
  bitmap: ImageBitmap;
  meshes: Mesh[];
  uniforms: {
    detailMap: { value: Texture };
    detailOn: { value: number };
    detailAlone: { value: number };
  };
}

export interface LoadedModelAsset {
  scene: Object3D;
  unassigned: WeakSet<Material>;
  rig: Rig;
  detail: DetailAsset | null;
  hasColor: boolean;
  box: Box3;
  center: Vector3;
  reach: number;
  sphere: Sphere;
}

const SPIN_RANGE: [number, number] = [0, 360];

export function swapKey(group: string): string {
  return `swap:${group}`;
}

export function unitOf(motion: Motion): string {
  return motion.kind === "slide" ? "m" : "deg";
}

function materialsOf(mesh: Mesh): Material[] {
  return Array.isArray(mesh.material) ? mesh.material : [mesh.material];
}

function readUserDataObject(value: unknown): Record<string, unknown> | null {
  let parsed = value;
  if (typeof parsed === "string") {
    try {
      parsed = JSON.parse(parsed);
    } catch {
      return null;
    }
  }
  return typeof parsed === "object" && parsed !== null
    ? (parsed as Record<string, unknown>)
    : null;
}

function numbers(value: unknown, count: number): value is number[] {
  return (
    Array.isArray(value) &&
    value.length === count &&
    value.every((each) => typeof each === "number" && Number.isFinite(each))
  );
}

function motionOf(part: Object3D, declared: unknown): Motion | null {
  const motion = readUserDataObject(declared);
  if (!motion) return null;
  const { kind, axis, range, group } = motion;
  if (kind === "hide") return { kind, part };
  if (kind === "swap") {
    return typeof group === "string" && group ? { kind, part, group } : null;
  }
  if (kind !== "slide" && kind !== "hinge" && kind !== "spin") return null;
  if (!numbers(axis, 3) || axis.every((each) => each === 0)) return null;
  const direction = new Vector3(axis[0], axis[1], axis[2]).normalize();
  if (kind === "spin") {
    return { kind, part, axis: direction, range: SPIN_RANGE };
  }
  if (!numbers(range, 2) || range[0] > range[1]) return null;
  return { kind, part, axis: direction, range: [range[0], range[1]] };
}

export function rigOf(scene: Object3D): Rig {
  const rig: Rig = { motions: [], markers: [], rest: new Map() };
  scene.traverse((object) => {
    const declared: unknown = object.userData.motion;
    if (declared !== undefined && declared !== null) {
      const motion = motionOf(object, declared);
      if (motion) {
        rig.motions.push(motion);
        rig.rest.set(object, {
          position: object.position.clone(),
          quaternion: object.quaternion.clone(),
          scale: object.scale.clone(),
          visible: object.visible,
        });
      }
    }
    if (
      object !== scene &&
      object.type === "Object3D" &&
      object.children.length === 0
    ) {
      rig.markers.push(object);
    }
  });
  return rig;
}

function hidePart(part: Object3D): void {
  if ((part as Bone).isBone) {
    part.scale.setScalar(0);
  } else {
    part.visible = false;
  }
}

export function applyPose(rig: Rig, values: Pose): void {
  for (const motion of rig.motions) {
    const { part } = motion;
    const rest = rig.rest.get(part);
    if (!rest) continue;
    part.position.copy(rest.position);
    part.quaternion.copy(rest.quaternion);
    part.scale.copy(rest.scale);
    part.visible = rest.visible;
    const value = values[part.uuid];
    switch (motion.kind) {
      case "slide":
        if (typeof value === "number") {
          part.position.addScaledVector(motion.axis, value);
        }
        break;
      case "hinge":
      case "spin":
        if (typeof value === "number") {
          part.quaternion.premultiply(
            new Quaternion().setFromAxisAngle(
              motion.axis,
              (value * Math.PI) / 180,
            ),
          );
        }
        break;
      case "hide":
        if (value === true) {
          hidePart(part);
        }
        break;
      case "swap": {
        const shown = values[swapKey(motion.group)];
        if (typeof shown === "string" && shown !== part.uuid) {
          hidePart(part);
        }
        break;
      }
    }
  }
}

const DETAIL_VERTEX = `
#ifndef USE_UV1
attribute vec2 uv1;
#endif
varying vec2 vDetailUv;
`;

const DETAIL_FRAGMENT = `
uniform sampler2D detailMap;
uniform float detailOn;
uniform float detailAlone;
varying vec2 vDetailUv;
`;

const DETAIL_SHADING = `
diffuseColor.rgb = mix( diffuseColor.rgb, vec3( ${MID_GRAY} ), detailAlone )
  * mix( 1.0, 2.0 * texture2D( detailMap, vDetailUv ).r, detailOn );
`;

export function shadeWithDetail(material: Material, detail: DetailAsset): () => void {
  const { onBeforeCompile, customProgramCacheKey } = material;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, detail.uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("void main() {", `${DETAIL_VERTEX}\nvoid main() {`)
      .replace("#include <uv_vertex>", "#include <uv_vertex>\nvDetailUv = uv1;");
    shader.fragmentShader = shader.fragmentShader
      .replace("void main() {", `${DETAIL_FRAGMENT}\nvoid main() {`)
      .replace("#include <map_fragment>", `#include <map_fragment>\n${DETAIL_SHADING}`)
      .replace(
        "#include <emissivemap_fragment>",
        "#include <emissivemap_fragment>\ntotalEmissiveRadiance *= 1.0 - detailAlone;",
      );
  };
  material.customProgramCacheKey = () => DETAIL_PROGRAM_KEY;
  material.needsUpdate = true;
  return () => {
    material.onBeforeCompile = onBeforeCompile;
    material.customProgramCacheKey = customProgramCacheKey;
    material.needsUpdate = true;
  };
}

function detailMeshesOf(scene: Object3D): Mesh[] {
  const meshes: Mesh[] = [];
  scene.traverse((object) => {
    if (!(object instanceof Mesh) || Array.isArray(object.material)) return;
    const file: unknown = (object.material as Material).userData.detail;
    if (typeof file === "string" && file) {
      meshes.push(object);
    }
  });
  return meshes;
}

function embeddedImages(parser: GLTFParser) {
  const loadImageSource = parser.loadImageSource;
  parser.loadImageSource = async (sourceIndex, imageLoader) => {
    const source = parser.json.images[sourceIndex];
    if (source.bufferView === undefined) {
      return loadImageSource.call(parser, sourceIndex, imageLoader);
    }
    const view: ArrayBuffer = await parser.getDependency(
      "bufferView",
      source.bufferView,
    );
    const bitmap = await createImageBitmap(
      new Blob([view], { type: source.mimeType }),
      { premultiplyAlpha: "none" },
    );
    const texture = new Texture(bitmap);
    texture.needsUpdate = true;
    texture.userData.mimeType = source.mimeType;
    return texture;
  };
  return { name: "modeling-3d-embedded-images" };
}

const gltfLoader = new GLTFLoader().register(embeddedImages);

async function readModel(response: Response): Promise<ArrayBuffer> {
  const bytes = await response.arrayBuffer();
  const [first, second] = new Uint8Array(bytes, 0, 2);
  // A host that sends a .gz file with a content encoding has had the browser unpack it already.
  if (first !== 0x1f || second !== 0x8b) return bytes;
  const unpacked = new Blob([bytes])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"));
  return new Response(unpacked).arrayBuffer();
}

/** The detail texture's file, or null without one, since a model shows without its surface detail too. */
async function fetchDetail(
  url: string | null,
  signal?: AbortSignal,
): Promise<Blob | null> {
  if (!url) return null;
  try {
    const response = await fetch(url, { signal });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}

export async function loadModelAsset(
  glbUrl: string,
  detailUrl: string | null,
  signal?: AbortSignal,
): Promise<LoadedModelAsset> {
  const detailRequest = fetchDetail(detailUrl, signal);
  const glbResponse = await fetch(glbUrl, { signal });
  if (!glbResponse.ok) {
    throw new Error(`Could not load 3D model (${glbResponse.status}).`);
  }
  const buffer = await readModel(glbResponse);
  if (signal?.aborted) throw new DOMException("Aborted", "AbortError");

  const { scene, parser } = await gltfLoader.parseAsync(buffer, "");
  if (signal?.aborted) {
    disposeObject3D(scene);
    throw new DOMException("Aborted", "AbortError");
  }

  const unassigned = new WeakSet<Material>();
  let hasAssignedMaterial = false;
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    object.layers.enable(MODEL_LAYER);
    for (const material of materialsOf(object)) {
      if (parser.associations.get(material)?.materials === undefined) {
        unassigned.add(material);
      } else {
        hasAssignedMaterial = true;
      }
      material.vertexColors = false;
      material.needsUpdate = true;
    }
  });

  const rig = rigOf(scene);

  let detail: DetailAsset | null = null;
  const detailMeshes = detailMeshesOf(scene);
  const detailFile = await detailRequest;
  if (detailFile && detailMeshes.length > 0 && !signal?.aborted) {
    try {
      const bitmap = await createImageBitmap(detailFile, {
        colorSpaceConversion: "none",
        premultiplyAlpha: "none",
      });
      const texture = new Texture(bitmap);
      // It is grayscale, so one channel holds all of it in a quarter of the memory.
      texture.format = RedFormat;
      texture.unpackAlignment = 1;
      texture.flipY = false;
      texture.magFilter = LinearFilter;
      texture.minFilter = LinearMipmapLinearFilter;
      texture.anisotropy = ANISOTROPY;
      texture.wrapS = ClampToEdgeWrapping;
      texture.wrapT = ClampToEdgeWrapping;
      // Once on the GPU, the unpacked image is only memory held twice.
      texture.onUpdate = () => bitmap.close();
      texture.needsUpdate = true;
      detail = {
        texture,
        bitmap,
        meshes: detailMeshes,
        uniforms: {
          detailMap: { value: texture },
          detailOn: { value: 1 },
          detailAlone: { value: 0 },
        },
      };
    } catch {
      // Leave the model rendered without surface detail if the optional texture fails.
    }
  }

  const box = new Box3().setFromObject(scene);
  const size = box.getSize(new Vector3());
  const center = box.getCenter(new Vector3());
  const reach = Math.max(size.x, size.y, size.z) || 1;
  const sphere = box.getBoundingSphere(new Sphere());

  return {
    scene,
    unassigned,
    rig,
    detail,
    hasColor: hasAssignedMaterial,
    box,
    center,
    reach,
    sphere,
  };
}

/**
 * Manages toggling between full colored materials, color-off clay, and detail shading
 * without mutating the underlying model geometry or losing original materials.
 */
export class SurfaceController {
  private originalMaterials = new Map<Mesh, Material | Material[]>();
  private clayMaterials = new Map<Material, MeshStandardMaterial>();
  private shadedRestores: Array<() => void> = [];
  private detailedSet: Set<Mesh>;

  constructor(private asset: LoadedModelAsset) {
    this.detailedSet = new Set(asset.detail?.meshes ?? []);
    asset.scene.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      this.originalMaterials.set(object, object.material);
    });
    if (asset.detail) {
      const unique = new Set<Material>();
      for (const mesh of asset.detail.meshes) {
        unique.add(mesh.material as Material);
      }
      for (const material of unique) {
        this.shadedRestores.push(shadeWithDetail(material, asset.detail));
      }
    }
  }

  private getClay(source: Material, neutralGray: boolean): MeshStandardMaterial {
    const key = source;
    let clay = this.clayMaterials.get(key);
    if (!clay) {
      const std = source as MeshStandardMaterial;
      clay = new MeshStandardMaterial({
        side: source.side,
        opacity: source.opacity,
        transparent: source.transparent,
        alphaTest: source.alphaTest,
        depthWrite: source.depthWrite,
        color: new Color(CLAY_COLOR),
        roughness: CLAY_ROUGHNESS,
        flatShading: std.flatShading,
      });
      this.clayMaterials.set(key, clay);
    }
    clay.color.set(neutralGray ? "#808080" : CLAY_COLOR);
    return clay;
  }

  apply(colorOn: boolean, detailOn: boolean): void {
    const detail = this.asset.detail;
    const effectiveDetail = detail !== null && detailOn;

    if (detail) {
      detail.uniforms.detailOn.value = effectiveDetail ? 1 : 0;
      detail.uniforms.detailAlone.value = !colorOn && effectiveDetail ? 1 : 0;
    }

    for (const [mesh, own] of this.originalMaterials.entries()) {
      const isDetailed = this.detailedSet.has(mesh);
      if (colorOn) {
        // Auto mode: original materials, except unassigned fallback materials show in clay.
        if (Array.isArray(own)) {
          mesh.material = own.map((part) =>
            this.asset.unassigned.has(part) ? this.getClay(part, false) : part,
          );
        } else {
          mesh.material = this.asset.unassigned.has(own)
            ? this.getClay(own, false)
            : own;
        }
      } else if (effectiveDetail && isDetailed) {
        // Detail-alone mode uses the original material with `detailAlone = 1` in the shader.
        mesh.material = own;
      } else {
        // Color off: show pure clay (or neutral mid-gray alongside detail-alone meshes).
        const neutral = effectiveDetail;
        if (Array.isArray(own)) {
          mesh.material = own.map((part) => this.getClay(part, neutral));
        } else {
          mesh.material = this.getClay(own, neutral);
        }
      }
    }
  }

  dispose(): void {
    for (const [mesh, own] of this.originalMaterials.entries()) {
      mesh.material = own;
    }
    for (const restore of this.shadedRestores) {
      restore();
    }
    for (const clay of this.clayMaterials.values()) {
      clay.dispose();
    }
    this.clayMaterials.clear();
    this.shadedRestores = [];
  }
}

export function disposeObject3D(scene: Object3D): void {
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    object.geometry.dispose();
    if (object instanceof SkinnedMesh) {
      object.skeleton.dispose();
    }
    for (const material of materialsOf(object)) {
      for (const value of Object.values(material)) {
        if (value && (value as Texture).isTexture) {
          (value as Texture).dispose();
        }
      }
      material.dispose();
    }
  });
}

export function disposeLoadedAsset(asset: LoadedModelAsset): void {
  if (asset.detail) {
    asset.detail.texture.dispose();
    asset.detail.bitmap.close();
  }
  disposeObject3D(asset.scene);
}

function lightDirection(rotationDeg: number, elevationDeg: number): Vector3 {
  return new Vector3().setFromSphericalCoords(
    1,
    MathUtils.degToRad(90 - elevationDeg),
    MathUtils.degToRad(rotationDeg),
  );
}

/** Matches the app's Auto lighting: RoomEnvironment IBL + 3 camera-following lights. */
export function createAutoLighting(gl: WebGLRenderer, scene: Scene) {
  const generator = new PMREMGenerator(gl);
  const room = new RoomEnvironment();
  const envTexture = generator.fromScene(room, 0.04).texture;
  room.dispose();
  generator.dispose();

  scene.environment = envTexture;
  scene.environmentIntensity = 0.45;

  const group = new Group();
  const key = new DirectionalLight(0xffffff, 3.0);
  key.position.copy(lightDirection(-48, 35));
  const fill = new DirectionalLight(0xffffff, 0.9);
  fill.position.copy(lightDirection(-48 + 110, 5));
  const rim = new DirectionalLight(0xffffff, 1.8);
  rim.position.copy(lightDirection(-48 + 185, 25));

  group.add(key, fill, rim);
  scene.add(group);

  return {
    syncCamera(camera: PerspectiveCamera) {
      group.quaternion.copy(camera.quaternion);
    },
    dispose() {
      envTexture.dispose();
      scene.environment = null;
      scene.remove(group);
    },
  };
}

const SHADOW_FRAGMENT = `
uniform sampler2D footprint;
uniform float softness;
uniform float strength;
uniform vec3 ink;
varying vec2 coords;
void main() {
  float level = softness * 5.0;
  vec2 stepSize = vec2(exp2(level) / 512.0);
  float shade = 0.0;
  for (int x = -1; x <= 1; x++) {
    for (int y = -1; y <= 1; y++) {
      vec2 offset = vec2(float(x), float(y));
      shade += textureLod(footprint, coords + offset * stepSize, level).r
        * (2.0 - abs(offset.x)) * (2.0 - abs(offset.y));
    }
  }
  gl_FragColor = vec4(ink, strength * pow(shade / 16.0, 1.6));
  #include <colorspace_fragment>
}
`;

export function createFloorShadow(asset: LoadedModelAsset) {
  const { center, box, reach } = asset;
  const base = box.min.y;

  const target = new WebGLRenderTarget(512, 512, {
    generateMipmaps: true,
    minFilter: LinearMipMapLinearFilter,
  });
  const depthMaterial = new MeshDepthMaterial({ side: DoubleSide });

  const half = reach * 0.85;
  const shadowCam = new OrthographicCamera(-half, half, half, -half, 0, reach * 0.4);
  shadowCam.layers.set(MODEL_LAYER);
  shadowCam.position.set(center.x, base - reach * 0.001, center.z);
  shadowCam.rotation.x = Math.PI / 2;
  shadowCam.updateMatrixWorld();

  const geometry = new PlaneGeometry(reach * 1.7, reach * 1.7);
  const material = new ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      ink: { value: new Color(SCENE_COLORS.shadow) },
      strength: { value: 0.55 * 0.8 },
      softness: { value: 0.5 },
      footprint: { value: target.texture },
    },
    vertexShader: `
      varying vec2 coords;
      void main() {
        coords = vec2(uv.x, 1.0 - uv.y);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: SHADOW_FRAGMENT,
  });

  const mesh = new Mesh(geometry, material);
  mesh.position.set(center.x, base + reach * 0.0001, center.z);
  mesh.rotation.x = -Math.PI / 2;

  let dirty = true;

  return {
    mesh,
    markDirty() {
      dirty = true;
    },
    update(gl: WebGLRenderer, scene: Scene) {
      if (!dirty) return;
      const previous = scene.overrideMaterial;
      const clearColor = gl.getClearColor(new Color());
      const clearAlpha = gl.getClearAlpha();
      try {
        scene.overrideMaterial = depthMaterial;
        gl.setClearColor(0, 0);
        gl.setRenderTarget(target);
        gl.render(scene, shadowCam);
        dirty = false;
      } finally {
        gl.setRenderTarget(null);
        gl.setClearColor(clearColor, clearAlpha);
        scene.overrideMaterial = previous;
      }
    },
    dispose() {
      target.dispose();
      depthMaterial.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}

/** Anti-aliased procedural ground grid scaled to the model's reach. */
export function createFloorGrid(asset: LoadedModelAsset) {
  const { center, box, reach } = asset;
  const base = box.min.y;
  const sectionSize = 10 ** Math.floor(Math.log10(reach));
  const cellSize = sectionSize / 10;
  const fadeDistance = reach * 12;
  const span = fadeDistance * 2.2;

  const geometry = new PlaneGeometry(span, span);
  const material = new ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
    uniforms: {
      uCellSize: { value: cellSize },
      uSectionSize: { value: sectionSize },
      uCellColor: { value: new Color(SCENE_COLORS.gridCell) },
      uSectionColor: { value: new Color(SCENE_COLORS.gridSection) },
      uFadeDistance: { value: fadeDistance },
      uOpacity: { value: 0.55 },
      uOrigin: { value: new Vector3(center.x, base, center.z) },
    },
    vertexShader: `
      varying vec3 vWorldPos;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorldPos = world.xyz;
        gl_Position = projectionMatrix * viewMatrix * world;
      }
    `,
    fragmentShader: `
      uniform float uCellSize;
      uniform float uSectionSize;
      uniform vec3 uCellColor;
      uniform vec3 uSectionColor;
      uniform float uFadeDistance;
      uniform float uOpacity;
      uniform vec3 uOrigin;
      varying vec3 vWorldPos;

      float gridLine(vec2 coord, float size, float width) {
        vec2 r = coord / size;
        vec2 grid = abs(fract(r - 0.5) - 0.5) / max(fwidth(r), vec2(1e-5));
        float line = min(grid.x, grid.y);
        return 1.0 - min(line / width, 1.0);
      }

      void main() {
        vec2 coord = vWorldPos.xz;
        float g1 = gridLine(coord, uCellSize, 1.0);
        float g2 = gridLine(coord, uSectionSize, 1.35);
        float dist = length(vWorldPos.xz - uOrigin.xz);
        float fade = 1.0 - smoothstep(uFadeDistance * 0.25, uFadeDistance, dist);
        vec3 color = mix(uCellColor, uSectionColor, min(1.0, g2));
        float alpha = max(g1 * 0.65, g2) * fade * uOpacity;
        if (alpha <= 0.002) discard;
        gl_FragColor = vec4(color, alpha);
        #include <colorspace_fragment>
      }
    `,
  });

  const mesh = new Mesh(geometry, material);
  mesh.position.set(center.x, base, center.z);
  mesh.rotation.x = -Math.PI / 2;
  mesh.userData.inStills = false;

  return {
    mesh,
    dispose() {
      geometry.dispose();
      material.dispose();
    },
  };
}

/** Optional GTAO ambient occlusion pass composited cleanly over the live canvas. */
export function createOcclusionPass(
  gl: WebGLRenderer,
  scene: Scene,
  camera: PerspectiveCamera,
  reach: number,
) {
  const supported = gl.extensions.has("EXT_color_buffer_float");
  if (!supported) {
    return {
      markDirty() {},
      render() {},
      dispose() {},
    };
  }

  const pass = new GTAOPass(scene, camera);
  pass.output = GTAOPass.OUTPUT.Off;
  pass.updateGtaoMaterial({ samples: 12 });
  pass.updatePdMaterial({ samples: 8, radius: 5 });
  pass.blendMaterial.uniforms.tDiffuse.value = pass.gtaoMap;
  pass.blendMaterial.uniforms.intensity.value = 0.65;
  const quad = new FullScreenQuad(pass.blendMaterial);

  const lastMatrix = new Matrix4();
  let dirty = true;
  const radius = reach * 0.05;

  return {
    markDirty() {
      dirty = true;
    },
    render(cssWidth: number, cssHeight: number) {
      const scale = Math.min(1, 1024 / Math.max(cssWidth, cssHeight, 1));
      const width = Math.max(1, Math.round(cssWidth * scale));
      const height = Math.max(1, Math.round(cssHeight * scale));

      if (
        dirty ||
        !lastMatrix.equals(camera.matrixWorld) ||
        pass.width !== width ||
        pass.height !== height
      ) {
        pass.setSize(width, height);
        pass.updateGtaoMaterial({ radius, thickness: radius * 2 });
        const savedMask = camera.layers.mask;
        camera.layers.set(MODEL_LAYER);
        try {
          pass.render(gl, pass.pdRenderTarget, pass.gtaoRenderTarget, 0, false);
        } finally {
          gl.setRenderTarget(null);
          camera.layers.mask = savedMask;
        }
        lastMatrix.copy(camera.matrixWorld);
        dirty = false;
      }

      const prevAutoClear = gl.autoClear;
      gl.autoClear = false;
      try {
        quad.render(gl);
      } finally {
        gl.autoClear = prevAutoClear;
      }
    },
    dispose() {
      pass.dispose();
      pass.gtaoMaterial.dispose();
      pass.blendMaterial.dispose();
      quad.dispose();
    },
  };
}

export function createConfiguredRenderer(canvas: HTMLCanvasElement): WebGLRenderer {
  const gl = new WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    preserveDrawingBuffer: false,
    powerPreference: "high-performance",
  });
  gl.outputColorSpace = SRGBColorSpace;
  gl.toneMapping = ACESFilmicToneMapping;
  gl.toneMappingExposure = 1.0;
  return gl;
}
