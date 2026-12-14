# Source from Bash inside the QNX toolchain container.
if [[ -n ${QNX_SDP_DIR:-} ]]; then
    qnx_sdp_candidates=("$QNX_SDP_DIR")
else
    qnx_sdp_candidates=(/opt/qnx/qnx800 /opt/qnx/home/qnx800)
fi

for qnx_sdp_candidate in "${qnx_sdp_candidates[@]}"; do
    if [[ -r "$qnx_sdp_candidate/qnxsdp-env.sh" ]]; then
        export QNX_SDP_DIR="$qnx_sdp_candidate"
        unset qnx_sdp_candidates qnx_sdp_candidate
        source "$QNX_SDP_DIR/qnxsdp-env.sh"
        return $?
    fi
done

unset qnx_sdp_candidates qnx_sdp_candidate
echo 'QNX SDP 8.0 environment is unavailable. Check the installation or set QNX_SDP_DIR.' >&2
return 2
