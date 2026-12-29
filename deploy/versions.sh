# The versions that ran on an environment, and going back to the one before. Used by deploy/remote-deploy.sh.
#
# Kept in .git/ (git never touches these files, and they aren't part of the code):
#   quality-good-<env>   the commits that started and answered, the newest last (KEEP_VERSIONS of them)
#   quality-now-<env>    the commit that was started last, whether it worked or not
# and the image of each good one, as quality-app:<env>-<commit>.

KEEP_VERSIONS=4   # the running one and the 3 before it

image_of() {  # $1 = env: the name docker compose runs, e.g. quality-app:prod
  deploy/docker.sh "$1" config --images | grep '^quality-app:' | head -1
}

started() { echo "$2" > ".git/quality-now-$1"; }   # $1 = env, $2 = commit

worked() {  # $1 = env, $2 = commit: remember it and its image, forget the oldest
  local env="$1" commit="$2" list=".git/quality-good-$1" tag
  docker tag "$(image_of "$env")" "quality-app:$env-$commit"
  touch "$list"
  { grep -vx "$commit" "$list" || true; echo "$commit"; } | tail -n "$KEEP_VERSIONS" > "$list.new"
  mv "$list.new" "$list"
  for tag in $(docker image ls quality-app --format '{{.Tag}}' | grep -E "^$env-[0-9a-f]{40}$" || true); do
    grep -qx "${tag#"$env-"}" "$list" || docker image rm "quality-app:$tag" > /dev/null || true
  done
}

# $1 = env: nginx reads its settings again and looks up the new web / mcp containers, without stopping. (A restart
# leaves nobody to answer for up to 10 seconds, not even with the «updating» page.) Settings with a mistake in them
# are refused, and it goes on with the ones it has.
reload_nginx() {
  deploy/docker.sh "$1" exec -T nginx sh -c 'nginx -t && nginx -s reload' < /dev/null
}

roll_back() {  # $1 = env, $2 = «reviewed» when someone looked at the changes of the database
  local env="$1" reviewed="${2:-}" list=".git/quality-good-$1" now to changed
  now="$(cat ".git/quality-now-$env" 2>/dev/null || true)"
  to="$(grep -vx "$now" "$list" 2>/dev/null | tail -1 || true)"
  if [ -z "$now" ] || [ -z "$to" ]; then
    echo "no version before this one is kept for $env yet" >&2; exit 6
  fi
  docker image inspect "quality-app:$env-$to" > /dev/null 2>&1 || { echo "the image of $to is gone" >&2; exit 6; }
  echo "== back from $(git log -1 --format='%h %s' "$now")"
  echo "==      to $(git log -1 --format='%h %s' "$to")"

  # the old code runs on the tables as the newer one left them: a new required column stops it from saving
  changed="$(git diff --name-only --diff-filter=AM "$to" "$now" -- 'quality/migrations/0*.py')"
  if [ -n "$changed" ] && [ "$reviewed" != reviewed ]; then
    echo "The newer version changed the database's tables:" >&2
    echo "$changed" >&2
    echo "Nothing was done. Review these files, then run it again as «reviewed», or fix the fault and deploy." >&2
    exit 7
  fi

  if [ "$env" = prod ]; then
    echo "== backup of prod before going back"
    deploy/backup.sh prod
  fi
  git reset --hard --quiet "$to"   # docker-compose.yml and nginx settings of that version
  docker tag "quality-app:$env-$to" "$(image_of "$env")"
  started "$env" "$to"
  deploy/docker.sh "$env" up -d --no-build --wait --remove-orphans
  reload_nginx "$env"
  # the version left behind isn't one to go back to
  { grep -vx "$now" "$list" || true; } > "$list.new" && mv "$list.new" "$list"
  deploy/docker.sh "$env" ps
  echo "== $env is back on $(git log -1 --format='%h %s')"
}
