using System;
using System.Collections.Generic;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Text;
using UnityEngine;

namespace LightSyncMod
{
    public class LightSyncModApi : IModApi
    {
        private const string DefaultHost = "127.0.0.1";
        private const int DefaultPort = 47720;
        private const float SendIntervalSeconds = 0.25f;
        private const float EnemyScanRadius = 35f;

        private static UdpClient _udp;
        private static IPEndPoint _endpoint;
        private static float _lastSendTime;
        private static int _lastHealth = -1;
        private static bool _wasDead;
        private static bool _wasBloodMoon;
        private static int _lastTargetedCount;
        private static long _seq;
        private static bool _loggedError;

        public void InitMod(Mod _modInstance)
        {
            try
            {
                _udp = new UdpClient();
                _endpoint = new IPEndPoint(IPAddress.Parse(DefaultHost), DefaultPort);
                ModEvents.GameUpdate.RegisterHandler(OnGameUpdate);
                ModEvents.GameShutdown.RegisterHandler(OnGameShutdown);
                Log.Out($"[LightSyncMod] Initialized. Streaming game state UDP to {DefaultHost}:{DefaultPort}");
            }
            catch (Exception ex)
            {
                Log.Error($"[LightSyncMod] Failed to initialize: {ex}");
            }
        }

        private static void OnGameShutdown(ref ModEvents.SGameShutdownData _data)
        {
            try
            {
                SendRaw("{\"in_game\":false,\"event\":\"shutdown\"}");
                _udp?.Close();
                _udp = null;
            }
            catch
            {
                // Best-effort cleanup on shutdown.
            }
        }

        private static void OnGameUpdate(ref ModEvents.SGameUpdateData _data)
        {
            try
            {
                if (_udp == null || _endpoint == null)
                    return;

                float now = Time.unscaledTime;
                var gm = GameManager.Instance;
                var world = gm != null ? gm.World : null;
                var player = world != null ? world.GetPrimaryPlayer() : null;

                if (world == null || player == null)
                {
                    if (now - _lastSendTime >= 1.5f)
                    {
                        _lastSendTime = now;
                        _lastHealth = -1;
                        _wasDead = false;
                        _wasBloodMoon = false;
                        _lastTargetedCount = 0;
                        SendRaw($"{{\"seq\":{++_seq},\"in_game\":false}}");
                    }
                    return;
                }

                int health = player.Health;
                int maxHealth = Math.Max(1, player.GetMaxHealth());
                bool isDead = player.IsDead();
                bool isBloodMoon = SkyManager.IsBloodMoonVisible() || world.isEventBloodMoon;

                bool tookDamage = _lastHealth >= 0 && health < _lastHealth && !isDead;
                int damageAmount = tookDamage ? (_lastHealth - health) : 0;

                bool urgent =
                    tookDamage ||
                    isDead != _wasDead ||
                    isBloodMoon != _wasBloodMoon;

                if (!urgent && (now - _lastSendTime) < SendIntervalSeconds)
                    return;

                _lastSendTime = now;
                _lastHealth = health;
                _wasDead = isDead;
                _wasBloodMoon = isBloodMoon;

                // Time & day info
                ulong worldTime = world.worldTime;
                int day = GameUtils.WorldTimeToDays(worldTime);
                int hour = GameUtils.WorldTimeToHours(worldTime);
                int minute = GameUtils.WorldTimeToMinutes(worldTime);
                int bloodMoonDay = GameStats.GetInt(EnumGameStats.BloodMoonDay);
                bool isBloodMoonDay = (bloodMoonDay > 0 && day == bloodMoonDay) || (day > 0 && day % 7 == 0);
                bool isDay = world.IsDaytime();
                bool isDark = world.IsDark();

                // Biome
                string biome = "unknown";
                try
                {
                    if (player.biomeStandingOn != null && !string.IsNullOrEmpty(player.biomeStandingOn.m_sBiomeName))
                        biome = player.biomeStandingOn.m_sBiomeName;
                }
                catch { }

                // Weather
                float rainfall = 0f;
                float snowfall = 0f;
                float fog = 0f;
                float wind = 0f;
                bool isStorm = false;
                try
                {
                    var wm = WeatherManager.Instance;
                    if (wm != null)
                    {
                        rainfall = wm.GetCurrentRainfallPercent();
                        snowfall = wm.GetCurrentSnowfallPercent();
                        fog = wm.GetCurrentCloudThicknessPercent();
                        wind = WeatherManager.GetWindSpeed();
                        if (player.biomeStandingOn != null)
                            isStorm = wm.IsStorming(player.biomeStandingOn.m_BiomeType);
                        if (!isStorm)
                            isStorm = rainfall > 0.65f || wind > 45f;
                    }
                }
                catch { }

                // Status buffs
                bool infected = false;
                float infectionPct = 0f;
                bool bleeding = false;
                bool stunned = false;
                bool onFire = false;
                bool injury = false;
                bool healing = false;
                bool freezing = false;
                bool overheating = false;
                bool encumbered = false;
                try
                {
                    if (player.Buffs != null)
                    {
                        bleeding = player.Buffs.HasBuff("buffInjuryBleeding");
                        stunned = player.Buffs.HasBuff("buffInjuryStunned01") ||
                                  player.Buffs.HasBuff("buffInjuryStunned02") ||
                                  player.Buffs.HasBuff("buffInjuryStunned03");
                        onFire = player.Buffs.HasBuff("buffIsOnFire");
                        injury = player.Buffs.HasBuff("buffLegBroken") ||
                                 player.Buffs.HasBuff("buffLegSprained") ||
                                 player.Buffs.HasBuff("buffInjuryConcussion") ||
                                 player.Buffs.HasBuff("buffArmBroken") ||
                                 player.Buffs.HasBuff("buffArmSprained");
                        healing = player.Buffs.HasBuff("buffHealHealth") ||
                                  player.Buffs.HasBuff("buffHealBandage") ||
                                  player.Buffs.HasBuff("buffDrugPainkillers");
                        freezing = player.Buffs.HasBuff("buffWeatherFreezing");
                        overheating = player.Buffs.HasBuff("buffWeatherHot");
                        encumbered = player.Buffs.HasBuff("buffEncumberedInv");

                        var inf = player.Buffs.GetBuff("buffInfectionMain");
                        if (inf != null)
                        {
                            float infVal = Mathf.Clamp01(player.Buffs.GetCustomVar("$buffInfectionMain") / 100f);
                            if (infVal > 0.001f)
                            {
                                infected = true;
                                infectionPct = infVal;
                            }
                        }
                        if (!infected && player.Buffs.HasBuff("buffInfectionCatch"))
                        {
                            infected = true;
                            infectionPct = 0.05f;
                        }
                    }
                }
                catch { }

                // Nearby zombies / aggro / special enemies / supply drops
                int zombiesNearby = 0;
                int zombiesAlerted = 0;
                int zombiesTargeted = 0;
                float closestZombieDist = -1f;
                bool screamerNearby = false;
                bool radiatedNearby = false;
                bool feralNearby = false;
                bool supplyDrop = false;
                try
                {
                    Vector3 pPos = player.position;
                    float radiusSq = EnemyScanRadius * EnemyScanRadius;
                    var list = world.Entities.list;
                    for (int i = 0; i < list.Count; i++)
                    {
                        var ent = list[i];
                        if (ent is EntitySupplyPlane || ent is EntitySupplyCrate)
                        {
                            supplyDrop = true;
                            continue;
                        }
                        var e = ent as EntityEnemy;
                        if (e == null || e.IsDead())
                            continue;

                        float distSq = (e.position - pPos).sqrMagnitude;
                        if (distSq > radiusSq)
                            continue;

                        zombiesNearby++;
                        float dist = Mathf.Sqrt(distSq);
                        if (closestZombieDist < 0f || dist < closestZombieDist)
                            closestZombieDist = dist;

                        string eName = e.EntityName != null ? e.EntityName.ToLowerInvariant() : "";
                        if (eName.Contains("screamer"))
                            screamerNearby = true;
                        if (eName.Contains("radiated"))
                            radiatedNearby = true;
                        if (eName.Contains("feral"))
                            feralNearby = true;

                        if (e.GetAttackTarget() == player)
                        {
                            zombiesTargeted++;
                            zombiesAlerted++;
                        }
                        else if (e.IsAlert)
                        {
                            zombiesAlerted++;
                        }
                    }
                }
                catch { }

                bool aggroChanged = (zombiesTargeted > 0) != (_lastTargetedCount > 0);
                _lastTargetedCount = zombiesTargeted;

                float staminaPct = 1f;
                float foodPct = 1f;
                float waterPct = 1f;
                bool inVehicle = false;
                bool crouching = false;
                try
                {
                    staminaPct = Mathf.Clamp01(player.Stamina / Mathf.Max(1f, player.Stats.Stamina.Max));
                    foodPct = Mathf.Clamp01(player.Stats.Food.Value / Mathf.Max(1f, player.Stats.Food.Max));
                    waterPct = Mathf.Clamp01(player.Stats.Water.Value / Mathf.Max(1f, player.Stats.Water.Max));
                    inVehicle = player.AttachedToEntity != null;
                    crouching = player.Crouching;
                }
                catch { }

                float healthPct = Mathf.Clamp01((float)health / maxHealth);

                var sb = new StringBuilder(768);
                sb.Append('{');
                sb.Append("\"seq\":").Append(++_seq);
                sb.Append(",\"in_game\":true");
                sb.Append(",\"day\":").Append(day);
                sb.Append(",\"hour\":").Append(hour);
                sb.Append(",\"minute\":").Append(minute);
                sb.Append(",\"is_day\":").Append(isDay ? "true" : "false");
                sb.Append(",\"is_dark\":").Append(isDark ? "true" : "false");
                sb.Append(",\"blood_moon_day\":").Append(bloodMoonDay);
                sb.Append(",\"is_blood_moon_day\":").Append(isBloodMoonDay ? "true" : "false");
                sb.Append(",\"is_blood_moon\":").Append(isBloodMoon ? "true" : "false");
                sb.Append(",\"health\":").Append(health);
                sb.Append(",\"max_health\":").Append(maxHealth);
                sb.Append(",\"health_pct\":").Append(F(healthPct));
                sb.Append(",\"stamina_pct\":").Append(F(staminaPct));
                sb.Append(",\"food_pct\":").Append(F(foodPct));
                sb.Append(",\"water_pct\":").Append(F(waterPct));
                sb.Append(",\"is_dead\":").Append(isDead ? "true" : "false");
                sb.Append(",\"took_damage\":").Append(tookDamage ? "true" : "false");
                sb.Append(",\"damage_amount\":").Append(damageAmount);
                sb.Append(",\"infected\":").Append(infected ? "true" : "false");
                sb.Append(",\"infection_pct\":").Append(F(infectionPct));
                sb.Append(",\"bleeding\":").Append(bleeding ? "true" : "false");
                sb.Append(",\"stunned\":").Append(stunned ? "true" : "false");
                sb.Append(",\"on_fire\":").Append(onFire ? "true" : "false");
                sb.Append(",\"injury\":").Append(injury ? "true" : "false");
                sb.Append(",\"healing\":").Append(healing ? "true" : "false");
                sb.Append(",\"freezing\":").Append(freezing ? "true" : "false");
                sb.Append(",\"overheating\":").Append(overheating ? "true" : "false");
                sb.Append(",\"encumbered\":").Append(encumbered ? "true" : "false");
                sb.Append(",\"screamer_nearby\":").Append(screamerNearby ? "true" : "false");
                sb.Append(",\"radiated_nearby\":").Append(radiatedNearby ? "true" : "false");
                sb.Append(",\"feral_nearby\":").Append(feralNearby ? "true" : "false");
                sb.Append(",\"supply_drop\":").Append(supplyDrop ? "true" : "false");
                sb.Append(",\"in_vehicle\":").Append(inVehicle ? "true" : "false");
                sb.Append(",\"crouching\":").Append(crouching ? "true" : "false");
                sb.Append(",\"biome\":\"").Append(Escape(biome)).Append('"');
                sb.Append(",\"rainfall\":").Append(F(rainfall));
                sb.Append(",\"snowfall\":").Append(F(snowfall));
                sb.Append(",\"fog\":").Append(F(fog));
                sb.Append(",\"wind\":").Append(F(wind));
                sb.Append(",\"is_storm\":").Append(isStorm ? "true" : "false");
                sb.Append(",\"zombies_nearby\":").Append(zombiesNearby);
                sb.Append(",\"zombies_alerted\":").Append(zombiesAlerted);
                sb.Append(",\"zombies_targeted\":").Append(zombiesTargeted);
                sb.Append(",\"closest_zombie_dist\":").Append(F(closestZombieDist));
                sb.Append(",\"aggro_changed\":").Append(aggroChanged ? "true" : "false");
                sb.Append('}');

                SendRaw(sb.ToString());
            }
            catch (Exception ex)
            {
                if (!_loggedError)
                {
                    _loggedError = true;
                    Log.Warning($"[LightSyncMod] Update warning (suppressing repeats): {ex.Message}");
                }
            }
        }

        private static string F(float value)
        {
            if (float.IsNaN(value) || float.IsInfinity(value))
                return "0";
            return value.ToString("0.###", CultureInfo.InvariantCulture);
        }

        private static string Escape(string s)
        {
            if (string.IsNullOrEmpty(s))
                return "";
            return s.Replace("\\", "\\\\").Replace("\"", "\\\"");
        }

        private static void SendRaw(string json)
        {
            if (_udp == null || _endpoint == null)
                return;
            byte[] bytes = Encoding.UTF8.GetBytes(json);
            _udp.Send(bytes, bytes.Length, _endpoint);
        }
    }
}
