import { useEffect, useMemo } from "react";
import {
  ClampToEdgeWrapping,
  DataTexture,
  Mesh,
  MeshBasicMaterial,
  NearestFilter,
  RGBAFormat,
  type Material,
  type MeshStandardMaterial,
  type Texture,
} from "three";

import { shadeWith, type Detail } from "@/lib/scene/detail";
import { painted, type Look, type Palette } from "@/lib/scene/palette";

/** The textures the color view paints the palette and its glow into. */
type Paintable = { color: DataTexture; glow: DataTexture | null };

/**
 * While `on`, draw the palette's meshes with copies of the palette painted as `look` says: unlit when `flat`, so each
 * face shows its swatch's color as stored, rather than as the viewer's lighting shades it, and shaded by `detail` where
 * it covers them. Call it before the scene is disposed of, so each mesh has its own material back by then.
 */
export function useColorView(
  palette: Palette | null,
  on: boolean,
  look: Look,
  flat: boolean,
  detail: Detail | null,
): void {
  const textures = useMemo(
    () =>
      palette && {
        color: paintable(palette, palette.texture),
        glow: palette.glowTexture && paintable(palette, palette.glowTexture),
      },
    [palette],
  );
  useEffect(() => () => release(textures), [textures]);
  useEffect(() => {
    if (palette && textures && on) {
      paint(textures, palette, look);
    }
  }, [palette, textures, on, look]);
  useEffect(() => {
    if (palette && textures && on) {
      return drawWith(palette, textures, flat, detail);
    }
  }, [palette, textures, on, flat, detail]);
}

function release(textures: Paintable | null): void {
  textures?.color.dispose();
  textures?.glow?.dispose();
}

function paint(textures: Paintable, palette: Palette, look: Look): void {
  const { color, glow } = painted(palette, look);
  textures.color.image.data = color;
  textures.color.needsUpdate = true;
  if (textures.glow && glow) {
    textures.glow.image.data = glow;
    textures.glow.needsUpdate = true;
  }
}

/** Draw the palette's meshes with the painted textures, and return what puts their own materials back. */
function drawWith(
  palette: Palette,
  textures: Paintable,
  flat: boolean,
  detail: Detail | null,
): () => void {
  const kept = new Map<Mesh, Material>();
  const made: Material[] = [];
  for (const mesh of palette.meshes) {
    const own = mesh.material as MeshStandardMaterial;
    kept.set(mesh, own);
    let shown: Material;
    if (flat) {
      shown = new MeshBasicMaterial({ map: textures.color, toneMapped: false });
    } else {
      const lit = own.clone();
      lit.map = textures.color;
      lit.emissiveMap = textures.glow ?? own.emissiveMap;
      shown = lit;
    }
    if (detail?.meshes.includes(mesh)) {
      shadeWith(shown, detail);
    }
    made.push(shown);
    mesh.material = shown;
  }
  return () => {
    for (const [mesh, own] of kept) {
      mesh.material = own;
    }
    for (const material of made) {
      material.dispose();
    }
  };
}

/** A texture of the palette's size the view paints into, sampled as `like` is but always per pixel. */
function paintable(palette: Palette, like: Texture): DataTexture {
  const texture = new DataTexture(
    new Uint8Array(palette.width * palette.height * 4),
    palette.width,
    palette.height,
    RGBAFormat,
  );
  texture.colorSpace = like.colorSpace;
  texture.channel = like.channel;
  texture.flipY = false;
  texture.magFilter = NearestFilter;
  texture.minFilter = NearestFilter;
  texture.generateMipmaps = false;
  texture.wrapS = ClampToEdgeWrapping;
  texture.wrapT = ClampToEdgeWrapping;
  texture.offset.copy(like.offset);
  texture.repeat.copy(like.repeat);
  texture.center.copy(like.center);
  texture.rotation = like.rotation;
  return texture;
}
