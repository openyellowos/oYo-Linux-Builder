#!/bin/bash
#
# ClamAV の定義ファイル更新サービスを有効化し、重複する更新ユニットを無効化する
#
# 【目的】:
#   - Debian 13 (trixie) の clamav-freshclam 1.4.6+dfsg-1~deb13u1 は、
#     postinst で clamav-freshclam.service（常駐）、
#     clamav-freshclam-once.service（oneshot）、
#     clamav-freshclam-once.timer（daily）の3つを同時に有効化する。
#   - 常駐サービスと oneshot が同じログファイルを奪い合い、oneshot が
#     ロック失敗で failed になるため、常駐サービス方式に一本化する。
#   - ユニットが存在しない場合だけを明示的にスキップし、存在するユニットの
#     無効化に失敗した場合はビルドを失敗させる。
#
# 【撤廃条件】:
#   - Debian trixie の clamav-freshclam が修正版（once 系を postinst で
#     有効化しない版）へ更新されたことを新しい ISO で確認したら、
#     この disable 処理と system-preset の暫定対策を削除する。
#
# 【テスト用】:
#   - OYO_SYSTEMD_ROOT でオフライン検証用ルートを指定できる（既定: /）。
set -eu

SYSTEMD_ROOT="${OYO_SYSTEMD_ROOT:-/}"
SYSTEMD_ROOT="${SYSTEMD_ROOT%/}"
[ -n "$SYSTEMD_ROOT" ] || SYSTEMD_ROOT=/
PREFIX="${SYSTEMD_ROOT%/}"

run_systemctl() {
    systemctl --root="$SYSTEMD_ROOT" "$@"
}

unit_installed() {
    unit="$1"
    for dir in etc/systemd/system usr/lib/systemd/system lib/systemd/system; do
        if [ -e "$PREFIX/$dir/$unit" ] || [ -L "$PREFIX/$dir/$unit" ]; then
            return 0
        fi
    done
    return 1
}

# 常駐サービスを有効化する（失敗はビルドエラーにする）
run_systemctl enable clamav-freshclam

# 常駐サービスと競合する oneshot / timer を無効化する。
# 将来の Debian 修正版でユニット自体が削除された場合のみスキップする。
for unit in clamav-freshclam-once.service clamav-freshclam-once.timer; do
    if unit_installed "$unit"; then
        run_systemctl disable "$unit"
    else
        echo "[INFO] $unit is not installed; skipping (Debian fix may already be present)."
    fi
done

# 設定が実際に意図どおり反映されたことを検証する
if [ ! -L "$PREFIX/etc/systemd/system/multi-user.target.wants/clamav-freshclam.service" ]; then
    echo "[ERROR] clamav-freshclam.service was not enabled" >&2
    exit 1
fi
for link in \
    multi-user.target.wants/clamav-freshclam-once.service \
    timers.target.wants/clamav-freshclam-once.timer; do
    if [ -L "$PREFIX/etc/systemd/system/$link" ] || [ -e "$PREFIX/etc/systemd/system/$link" ]; then
        echo "[ERROR] redundant ClamAV unit is still enabled: $link" >&2
        exit 1
    fi
done
