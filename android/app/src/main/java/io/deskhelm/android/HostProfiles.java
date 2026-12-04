package io.deskhelm.android;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/** The encrypted store's complete set of host credentials and selected local ID. */
final class HostProfiles {
    static final int MAX_HOSTS = 32;
    private static final int MAX_ALIAS = 80;
    private static final int VERSION = 2;
    static final HostProfiles EMPTY = new HostProfiles(Collections.emptyList(), "");

    static final class Profile {
        final String id;
        final String alias;
        final PairedHost paired;

        Profile(String id, String alias, PairedHost paired) {
            this.id = id;
            this.alias = alias;
            this.paired = paired;
        }
    }

    final List<Profile> hosts;
    final String activeId;

    private HostProfiles(List<Profile> hosts, String activeId) {
        this.hosts = Collections.unmodifiableList(hosts);
        this.activeId = activeId;
    }

    Profile find(String id) {
        for (Profile profile : hosts) {
            if (profile.id.equals(id)) return profile;
        }
        return null;
    }

    boolean canAdd(PairingEndpoint endpoint) {
        if (hosts.size() < MAX_HOSTS) return true;
        for (Profile profile : hosts) {
            if (profile.paired.sameIdentity(endpoint)) return true;
        }
        return false;
    }

    HostProfiles add(PairedHost paired) {
        List<Profile> next = new ArrayList<>(hosts);
        for (int index = 0; index < next.size(); index++) {
            Profile previous = next.get(index);
            if (previous.paired.sameIdentity(paired.host)) {
                next.set(index, new Profile(previous.id, previous.alias, paired));
                return new HostProfiles(next, previous.id);
            }
        }
        if (next.size() >= MAX_HOSTS) throw new IllegalArgumentException();
        String id = UUID.randomUUID().toString();
        next.add(new Profile(id, "", paired));
        return new HostProfiles(next, id);
    }

    HostProfiles select(String id) {
        if (activeId.equals(id)) return this;
        if (find(id) == null) throw new IllegalArgumentException();
        return new HostProfiles(hosts, id);
    }

    HostProfiles forget(String id) {
        Profile profile = find(id);
        if (profile == null) return this;
        List<Profile> next = new ArrayList<>(hosts);
        next.remove(profile);
        String selected = activeId;
        if (id.equals(activeId)) selected = next.isEmpty() ? "" : next.get(0).id;
        return new HostProfiles(next, selected);
    }

    JSONObject toRecord() throws JSONException {
        JSONArray records = new JSONArray();
        for (Profile profile : hosts) {
            records.put(new JSONObject().put("id", profile.id).put("alias", profile.alias)
                    .put("credential", profile.paired.toRecord()));
        }
        return new JSONObject().put("version", VERSION).put("active_id", activeId).put("hosts", records);
    }

    static HostProfiles fromRecord(JSONObject record) throws JSONException {
        if (!Integer.valueOf(VERSION).equals(record.opt("version"))) throw new JSONException("Invalid host profiles");
        JSONArray entries = record.getJSONArray("hosts");
        if (entries.length() > MAX_HOSTS) throw new JSONException("Too many host profiles");
        List<Profile> hosts = new ArrayList<>(entries.length());
        Set<String> ids = new HashSet<>();
        for (int index = 0; index < entries.length(); index++) {
            JSONObject entry = entries.getJSONObject(index);
            String id = entry.getString("id");
            String alias = entry.getString("alias");
            if (!UUID.fromString(id).toString().equals(id) || !ids.add(id) || alias.length() > MAX_ALIAS) {
                throw new JSONException("Invalid host profile");
            }
            PairedHost paired = PairedHost.fromRecord(entry.getJSONObject("credential"));
            for (Profile previous : hosts) {
                if (previous.paired.sameIdentity(paired.host)) throw new JSONException("Duplicate host profile");
            }
            hosts.add(new Profile(id, alias, paired));
        }
        String selected = record.getString("active_id");
        if (hosts.isEmpty() ? !selected.isEmpty() : !ids.contains(selected)) {
            throw new JSONException("Invalid selected host");
        }
        return new HostProfiles(hosts, selected);
    }
}
