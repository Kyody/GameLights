package com.gamelights;

import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.minecraft.client.MinecraftClient;
import net.minecraft.client.network.ClientPlayerEntity;
import net.minecraft.entity.effect.StatusEffects;
import net.minecraft.world.World;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;

public class GameLightsClient implements ClientModInitializer {
    private static final String HOST = "127.0.0.1";
    private static final int PORT = 47722;

    private DatagramSocket socket;
    private InetAddress address;
    private int tickCounter = 0;
    private float lastHealth = -1f;

    @Override
    public void onInitializeClient() {
        try {
            socket = new DatagramSocket();
            address = InetAddress.getByName(HOST);
        } catch (Exception ignored) {
            return;
        }

        ClientTickEvents.END_CLIENT_TICK.register(this::onTick);
    }

    private void onTick(MinecraftClient client) {
        if (socket == null || address == null) return;
        ClientPlayerEntity player = client.player;
        World world = client.world;

        if (player == null || world == null) {
            if (++tickCounter >= 30) {
                tickCounter = 0;
                lastHealth = -1f;
                send("{\"in_game\":false}");
            }
            return;
        }

        float hp = player.getHealth();
        float maxHp = Math.max(1f, player.getMaxHealth());
        boolean tookDamage = lastHealth >= 0f && hp < lastHealth && !player.isDead();
        lastHealth = hp;

        if (!tookDamage && ++tickCounter < 5) return; // ~4 updates/sec (or instant on hit)
        tickCounter = 0;

        String dim = world.getRegistryKey().getValue().getPath();
        String biome = world.getBiome(player.getBlockPos()).getKey()
                .map(k -> k.getValue().getPath())
                .orElse("unknown");
        long time = world.getTimeOfDay();
        boolean raining = world.isRaining();
        boolean thundering = world.isThundering();
        boolean onFire = player.isOnFire();
        boolean underwater = player.isSubmergedInWater();
        boolean poisoned = player.hasStatusEffect(StatusEffects.POISON) || player.hasStatusEffect(StatusEffects.WITHER);
        boolean isDead = player.isDead();
        float airPct = Math.max(0f, Math.min(1f, player.getAir() / (float) Math.max(1, player.getMaxAir())));

        String json = "{"
                + "\"in_game\":true"
                + ",\"dimension\":\"" + dim + "\""
                + ",\"biome\":\"" + biome + "\""
                + ",\"time\":" + time
                + ",\"raining\":" + raining
                + ",\"thundering\":" + thundering
                + ",\"health_pct\":" + (hp / maxHp)
                + ",\"took_damage\":" + tookDamage
                + ",\"on_fire\":" + onFire
                + ",\"underwater\":" + underwater
                + ",\"air_pct\":" + airPct
                + ",\"poisoned\":" + poisoned
                + ",\"is_dead\":" + isDead
                + "}";
        send(json);
    }

    private void send(String json) {
        try {
            byte[] data = json.getBytes(StandardCharsets.UTF_8);
            socket.send(new DatagramPacket(data, data.length, address, PORT));
        } catch (Exception ignored) {
        }
    }
}
