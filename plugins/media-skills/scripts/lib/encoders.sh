# shellcheck shell=bash
# The ONE encoder table of the kdenlive skill (also used by the plugin's optimize_video).
#
# Abstract profiles x backends:
#   profiles: youtube  archive  archive-av1  messaging  draft   (export.sh)
#             edit (normalize.sh intermediates)   optimize (optimize_video, long-term archive)
#   backends: nvenc  videotoolbox  vaapi  software
#
# Usage (after sourcing portable.sh and config.sh, and setting ENC_FFMPEG):
#   ENC_FFMPEG=("$KMEDIA" ffmpeg)        # the ffmpeg command whose encoders will be used
#   enc_pick PROFILE || exit $?          # sets ENC_BACKEND and ENC_CODEC (tested with 1 frame)
#   read_lines pre enc_ffmpeg_pre        # args to put BEFORE -i (vaapi device)
#   vf="$vf$(enc_vf_suffix)"             # append to the -vf chain (vaapi upload)
#   read_lines v enc_ffmpeg_video PROFILE GOP   # -c:v ... -g GOP [-forced-idr 1]
#   read_lines v enc_melt_video PROFILE  # melt avformat consumer properties
#
# Backend choice: MEDIA_FORCE_ENCODER=nvenc|videotoolbox|vaapi|software (env or config) wins.
# Otherwise env_detect gpu.best (nvidia -> nvenc, apple -> videotoolbox, vaapi -> vaapi) is tried
# first, then vaapi if a render device exists, then software; each one only if a real 1-frame
# encode with that codec works. NVENC-only options (-forced-idr, rc=vbr, cq) are never used
# with another backend. The NVENC rows are the tested reference; keep them byte-for-byte.

ENC_BACKEND=""
ENC_CODEC=""
ENC_TESTED=" "   # cache of "backend:codec=0|1" results for this process

enc_msg() { echo "[encoders] $*" >&2; }

enc_vaapi_device() { cfg MEDIA_VAAPI_DEVICE /dev/dri/renderD128; }

# enc_codec PROFILE BACKEND -> ffmpeg codec name(s) for that cell; empty = not available.
# Software AV1 lists two candidates (libsvtav1 preferred, libaom-av1 as fallback).
enc_codec() {
  local fam
  case $1 in
    youtube|messaging|draft|edit) fam=h264 ;;
    archive|optimize) fam=hevc ;;
    archive-av1) fam=av1 ;;
    *) return 0 ;;
  esac
  case $2:$fam in
    nvenc:*) echo "${fam}_nvenc" ;;
    vaapi:*) echo "${fam}_vaapi" ;;
    videotoolbox:av1) ;;
    videotoolbox:*) echo "${fam}_videotoolbox" ;;
    software:h264) echo libx264 ;;
    software:hevc) echo libx265 ;;
    software:av1) echo "libsvtav1 libaom-av1" ;;
  esac
}

enc_known_profile() {
  case $1 in youtube|archive|archive-av1|messaging|draft|edit|optimize) return 0 ;; esac
  return 1
}

# enc_preferred -> backend suggested by env_detect gpu.best
enc_preferred() {
  local plugin_dir=${PLUGIN_DIR:?} best
  best=$("$plugin_dir/scripts/env_detect" 2>/dev/null | sed -n 's/.*"gpu": {"best": "\([a-z]*\)".*/\1/p' | head -n 1)
  case $best in
    nvidia) echo nvenc ;;
    apple) echo videotoolbox ;;
    vaapi) echo vaapi ;;
    *) echo software ;;
  esac
}

# enc_test BACKEND CODEC -> encode one test frame with ENC_FFMPEG
enc_test() {
  local backend=$1 codec=$2 key="$1:$2" rc
  case $ENC_TESTED in *" $key=0 "*) return 0 ;; *" $key=1 "*) return 1 ;; esac
  local -a pre=() vf=(-vf format=yuv420p)
  if [[ $backend == vaapi ]]; then
    pre=(-vaapi_device "$(enc_vaapi_device)"); vf=(-vf "format=nv12,hwupload")
  fi
  if "${ENC_FFMPEG[@]}" -nostdin -hide_banner -loglevel error "${pre[@]+"${pre[@]}"}" -f lavfi -i testsrc2=size=640x360:rate=25 \
       -frames:v 1 "${vf[@]}" -c:v "$codec" -f null - >/dev/null 2>&1; then rc=0; else rc=1; fi
  ENC_TESTED="$ENC_TESTED$key=$rc "
  return $rc
}

# enc_pick PROFILE -> sets ENC_BACKEND / ENC_CODEC. Returns 1 if nothing works, 2 on a bad profile.
enc_pick() {
  local profile=$1 forced cands b c
  enc_known_profile "$profile" || { enc_msg "ERROR: unknown profile: $profile"; return 2; }
  forced=$(lower "$(cfg MEDIA_FORCE_ENCODER)")
  if [[ -n $forced ]]; then
    case $forced in nvenc|videotoolbox|vaapi|software) cands=$forced ;;
      *) enc_msg "ERROR: MEDIA_FORCE_ENCODER must be nvenc, videotoolbox, vaapi or software (got '$forced')"; return 2 ;;
    esac
  else
    cands=$(enc_preferred)
    [[ $cands != vaapi && -e $(enc_vaapi_device) ]] && cands="$cands vaapi"
    [[ $cands != *software* ]] && cands="$cands software"
  fi
  for b in $cands; do
    for c in $(enc_codec "$profile" "$b"); do
      if enc_test "$b" "$c"; then ENC_BACKEND=$b; ENC_CODEC=$c; return 0; fi
      [[ -n $forced ]] && enc_msg "WARNING: $c ($b) does not work with this ffmpeg"
    done
  done
  if [[ $profile == archive-av1 ]]; then
    enc_msg "ERROR: no working AV1 encoder (tried: $cands). Use the 'archive' profile (HEVC) instead."
  else
    enc_msg "ERROR: no working encoder for profile '$profile' (tried: $cands)."
  fi
  return 1
}

# enc_ffmpeg_pre -> arguments that must go before -i
enc_ffmpeg_pre() {
  [[ $ENC_BACKEND == vaapi ]] && printf '%s\n' -vaapi_device "$(enc_vaapi_device)"
  return 0
}

# enc_vf_suffix -> text to append to a -vf chain (",format=nv12,hwupload" for vaapi)
enc_vf_suffix() { [[ $ENC_BACKEND == vaapi ]] && printf ',format=nv12,hwupload'; return 0; }

# enc_ffmpeg_video PROFILE GOP -> ffmpeg video encoder arguments, one per line
enc_ffmpeg_video() {
  local p=$1 g=$2 c=$ENC_CODEC
  case $ENC_BACKEND:$p in
    # --- NVENC: tested reference parameters, keep byte-for-byte
    nvenc:youtube)     printf '%s\n' -c:v h264_nvenc -preset p6 -rc vbr -cq 19 -b:v 0 -profile:v high -pix_fmt yuv420p ;;
    nvenc:archive)     printf '%s\n' -c:v hevc_nvenc -preset p6 -rc vbr -cq 22 -b:v 0 -pix_fmt p010le -tag:v hvc1 ;;
    nvenc:archive-av1) printf '%s\n' -c:v av1_nvenc -preset p6 -rc vbr -cq 28 -b:v 0 -pix_fmt p010le ;;
    nvenc:messaging)   printf '%s\n' -c:v h264_nvenc -preset p6 -rc vbr -b:v 2M -maxrate 3M -bufsize 6M -profile:v high -pix_fmt yuv420p ;;
    nvenc:draft)       printf '%s\n' -c:v h264_nvenc -preset p2 -rc vbr -cq 28 -b:v 0 -pix_fmt yuv420p ;;
    nvenc:edit)        printf '%s\n' -c:v h264_nvenc -preset p5 -rc vbr -cq 18 -b:v 0 -bf 0 -profile:v high ;;
    nvenc:optimize)    printf '%s\n' -c:v hevc_nvenc -preset p6 -rc vbr -cq "$(enc_optimize_q)" -b:v 0 -tag:v hvc1 ;;
    # --- VideoToolbox (macOS; -q:v needs Apple Silicon, otherwise the test fails and software is used)
    videotoolbox:youtube)   printf '%s\n' -c:v h264_videotoolbox -q:v 65 -profile:v high -pix_fmt yuv420p ;;
    videotoolbox:archive)   printf '%s\n' -c:v hevc_videotoolbox -q:v 60 -profile:v main10 -pix_fmt p010le -tag:v hvc1 ;;
    videotoolbox:messaging) printf '%s\n' -c:v h264_videotoolbox -b:v 2M -maxrate 3M -bufsize 6M -profile:v high -pix_fmt yuv420p ;;
    videotoolbox:draft)     printf '%s\n' -c:v h264_videotoolbox -q:v 45 -pix_fmt yuv420p ;;
    videotoolbox:edit)      printf '%s\n' -c:v h264_videotoolbox -q:v 75 -bf 0 -profile:v high ;;
    videotoolbox:optimize)  printf '%s\n' -c:v hevc_videotoolbox -q:v 55 -tag:v hvc1 ;;
    # --- VAAPI (Linux Intel/AMD; 8-bit nv12 upload for portability)
    vaapi:youtube)     printf '%s\n' -c:v h264_vaapi -rc_mode CQP -qp 20 -profile:v high ;;
    vaapi:archive)     printf '%s\n' -c:v hevc_vaapi -rc_mode CQP -qp 24 -tag:v hvc1 ;;
    vaapi:archive-av1) printf '%s\n' -c:v av1_vaapi -rc_mode CQP -qp 30 ;;
    vaapi:messaging)   printf '%s\n' -c:v h264_vaapi -rc_mode VBR -b:v 2M -maxrate 3M -bufsize 6M -profile:v high ;;
    vaapi:draft)       printf '%s\n' -c:v h264_vaapi -rc_mode CQP -qp 28 ;;
    vaapi:edit)        printf '%s\n' -c:v h264_vaapi -rc_mode CQP -qp 18 -bf 0 -profile:v high ;;
    vaapi:optimize)    printf '%s\n' -c:v hevc_vaapi -rc_mode CQP -qp "$(enc_optimize_q)" -tag:v hvc1 ;;
    # --- Software (quality roughly equivalent to the NVENC rows)
    software:youtube)   printf '%s\n' -c:v libx264 -preset medium -crf 19 -profile:v high -pix_fmt yuv420p ;;
    software:archive)   printf '%s\n' -c:v libx265 -preset medium -crf 22 -pix_fmt yuv420p10le -tag:v hvc1 -x265-params log-level=error ;;
    software:archive-av1)
      if [[ $c == libsvtav1 ]]; then printf '%s\n' -c:v libsvtav1 -preset 6 -crf 30 -pix_fmt yuv420p10le
      else printf '%s\n' -c:v libaom-av1 -cpu-used 6 -row-mt 1 -crf 30 -b:v 0 -pix_fmt yuv420p10le; fi ;;
    software:messaging) printf '%s\n' -c:v libx264 -preset medium -b:v 2M -maxrate 3M -bufsize 6M -profile:v high -pix_fmt yuv420p ;;
    software:draft)     printf '%s\n' -c:v libx264 -preset veryfast -crf 28 -pix_fmt yuv420p ;;
    software:edit)      printf '%s\n' -c:v libx264 -preset fast -crf 17 -bf 0 -profile:v high ;;
    software:optimize)  printf '%s\n' -c:v libx265 -crf "$(enc_optimize_q)" -preset "$(cfg MEDIA_OPTIMIZE_PRESET medium)" -tag:v hvc1 ;;
    *) enc_msg "ERROR: no table entry for $ENC_BACKEND:$p"; return 2 ;;
  esac
  printf '%s\n' -g "$g"
  # Without forced IDR, NVENC keyframes are not seekable; other encoders emit IDR keyframes already.
  [[ $ENC_BACKEND == nvenc ]] && printf '%s\n' -forced-idr 1
  return 0
}

# enc_melt_video PROFILE -> melt avformat consumer properties (key=value), one per line.
# GOP and B-frames per profile come from the tested NVENC rows.
enc_melt_video() {
  local p=$1 c=$ENC_CODEC dev
  dev=$(enc_vaapi_device)
  case $ENC_BACKEND:$p in
    # --- NVENC: tested reference parameters, keep byte-for-byte
    nvenc:youtube)     printf '%s\n' vcodec=h264_nvenc preset=p6 rc=vbr cq=19 vb=0 g=60 forced-idr=1 bf=2 profile=high pix_fmt=yuv420p ;;
    nvenc:archive)     printf '%s\n' vcodec=hevc_nvenc preset=p6 rc=vbr cq=22 vb=0 g=120 forced-idr=1 pix_fmt=p010le vtag=hvc1 ;;
    nvenc:archive-av1) printf '%s\n' vcodec=av1_nvenc preset=p6 rc=vbr cq=28 vb=0 g=120 forced-idr=1 pix_fmt=p010le ;;
    nvenc:messaging)   printf '%s\n' vcodec=h264_nvenc preset=p6 rc=vbr vb=2M maxrate=3M bufsize=6M g=60 forced-idr=1 profile=high pix_fmt=yuv420p ;;
    nvenc:draft)       printf '%s\n' vcodec=h264_nvenc preset=p2 rc=vbr cq=28 vb=0 g=50 forced-idr=1 pix_fmt=yuv420p ;;
    # --- VideoToolbox (unverified: qscale maps to -q:v)
    videotoolbox:youtube)   printf '%s\n' vcodec=h264_videotoolbox qscale=65 g=60 profile=high pix_fmt=yuv420p ;;
    videotoolbox:archive)   printf '%s\n' vcodec=hevc_videotoolbox qscale=60 g=120 profile=main10 pix_fmt=p010le vtag=hvc1 ;;
    videotoolbox:messaging) printf '%s\n' vcodec=h264_videotoolbox vb=2M maxrate=3M bufsize=6M g=60 profile=high pix_fmt=yuv420p ;;
    videotoolbox:draft)     printf '%s\n' vcodec=h264_videotoolbox qscale=45 g=50 pix_fmt=yuv420p ;;
    # --- VAAPI
    vaapi:youtube)     printf '%s\n' "vaapi_device=$dev" vf=format=nv12,hwupload vcodec=h264_vaapi rc_mode=CQP qp=20 g=60 bf=2 profile=high ;;
    vaapi:archive)     printf '%s\n' "vaapi_device=$dev" vf=format=nv12,hwupload vcodec=hevc_vaapi rc_mode=CQP qp=24 g=120 vtag=hvc1 ;;
    vaapi:archive-av1) printf '%s\n' "vaapi_device=$dev" vf=format=nv12,hwupload vcodec=av1_vaapi rc_mode=CQP qp=30 g=120 ;;
    vaapi:messaging)   printf '%s\n' "vaapi_device=$dev" vf=format=nv12,hwupload vcodec=h264_vaapi rc_mode=VBR vb=2M maxrate=3M bufsize=6M g=60 profile=high ;;
    vaapi:draft)       printf '%s\n' "vaapi_device=$dev" vf=format=nv12,hwupload vcodec=h264_vaapi rc_mode=CQP qp=28 g=50 ;;
    # --- Software
    software:youtube)   printf '%s\n' vcodec=libx264 preset=medium crf=19 g=60 bf=2 profile=high pix_fmt=yuv420p ;;
    software:archive)   printf '%s\n' vcodec=libx265 preset=medium crf=22 g=120 pix_fmt=yuv420p10le vtag=hvc1 x265-params=log-level=error ;;
    software:archive-av1)
      if [[ $c == libsvtav1 ]]; then printf '%s\n' vcodec=libsvtav1 preset=6 crf=30 g=120 pix_fmt=yuv420p10le
      else printf '%s\n' vcodec=libaom-av1 cpu-used=6 row-mt=1 crf=30 vb=0 g=120 pix_fmt=yuv420p10le; fi ;;
    software:messaging) printf '%s\n' vcodec=libx264 preset=medium vb=2M maxrate=3M bufsize=6M g=60 profile=high pix_fmt=yuv420p ;;
    software:draft)     printf '%s\n' vcodec=libx264 preset=veryfast crf=28 g=50 pix_fmt=yuv420p ;;
    *) enc_msg "ERROR: no melt table entry for $ENC_BACKEND:$p"; return 2 ;;
  esac
}

# Quality value of the optimize profile (CRF for software, cq/qp/q for hardware).
enc_optimize_q() {
  local q; q=$(cfg MEDIA_OPTIMIZE_CRF 28)
  if [[ $ENC_BACKEND == videotoolbox ]]; then echo $(( 100 - q * 3 / 2 )); else echo "$q"; fi
}

# enc_label -> "codec (backend)" for logs and RESULT_OK
enc_label() { printf '%s' "$ENC_CODEC"; }
