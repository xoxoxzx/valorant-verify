import discord
from discord.ext import commands
import itertools
import json
import os
import random
import aiohttp
import asyncio
from typing import Optional, Dict, List

# Discord 봇 설정
intents = discord.Intents.default()
intents.message_content = True
intents.members = True 
bot = commands.Bot(command_prefix='!', intents=intents)

# 라이엇 API 설정
RIOT_API_KEY = 'RGAPI-df020d85-1dd2-4383-8107-43750c7c6622'  # 여기에 라이엇 API 키를 입력하세요
RIOT_API_BASE = 'https://asia.api.riotgames.com'
VALORANT_API_BASE = 'https://ap.api.riotgames.com'

# 게임 데이터
players = {} 
user_data = {} 

# 발로란트 티어별 점수 (현재 시즌 기준)
TIER_POINTS = {
    "아이언": 5,
    "브론즈": 10,
    "실버": 15,
    "골드": 20,
    "플래티넘": 25,
    "다이아몬드": 35,
    "다이아": 35,
    "어센던트": 40,
    "초월자": 40,
    "이모탈": 45,
    "불멸": 45,
    "레디언트": 55,
    "레디": 55,
}

# 라이엇 API 티어 매핑 (영문 -> 한글)
RIOT_TIER_MAP = {
    "IRON": "아이언",
    "BRONZE": "브론즈",
    "SILVER": "실버",
    "GOLD": "골드",
    "PLATINUM": "플래티넘",
    "DIAMOND": "다이아몬드",
    "ASCENDANT": "어센던트",
    "IMMORTAL": "이모탈",
    "RADIANT": "레디언트"
}

def load_user_data():
    """저장된 유저 데이터 로드"""
    global user_data
    if os.path.exists('user_data.json'):
        with open('user_data.json', 'r', encoding='utf-8') as f:
            user_data = json.load(f)

def save_user_data():
    """유저 데이터 저장"""
    with open('user_data.json', 'w', encoding='utf-8') as f:
        json.dump(user_data, f, ensure_ascii=False, indent=2)

async def get_account_by_riot_id(game_name: str, tag_line: str) -> Optional[Dict]:
    """라이엇 ID로 계정 정보 조회 (예: 닉네임#KR1)"""
    url = f"{RIOT_API_BASE}/riot/account/v1/accounts/by-riot-id/{game_name}/{tag_line}"
    headers = {"X-Riot-Token": RIOT_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                return await response.json()
            return None

async def get_valorant_mmr(puuid: str) -> Optional[Dict]:
    """PUUID로 발로란트 MMR 정보 조회"""
    url = f"{VALORANT_API_BASE}/val/ranked/v1/by-puuid/{puuid}"
    headers = {"X-Riot-Token": RIOT_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                return await response.json()
            return None

def get_highest_tier_from_mmr_data(mmr_data: Dict) -> tuple:
    """MMR 데이터에서 최고 티어 추출"""
    if not mmr_data or 'queueSkills' not in mmr_data:
        return None, None
    
    # 경쟁전(competitive) 데이터 찾기
    competitive_data = None
    for queue in mmr_data.get('queueSkills', []):
        if queue.get('queueSkill', {}).get('seasonalInfoBySeasonID'):
            competitive_data = queue
            break
    
    if not competitive_data:
        return None, None
    
    # 모든 시즌의 티어 중 최고 티어 찾기
    seasonal_info = competitive_data['queueSkill']['seasonalInfoBySeasonID']
    highest_tier = None
    highest_tier_value = 0
    
    for season_id, season_data in seasonal_info.items():
        tier_name = season_data.get('competitiveTier')
        if tier_name and tier_name > highest_tier_value:
            highest_tier_value = tier_name
            highest_tier = season_data
    
    if highest_tier:
        tier_num = highest_tier.get('competitiveTier', 0)
        # 티어 번호를 티어명으로 변환 (3~8: 아이언, 9~14: 브론즈, ...)
        tier_division = (tier_num - 3) // 3
        tier_names = ["아이언", "브론즈", "실버", "골드", "플래티넘", "다이아몬드", "어센던트", "이모탈", "레디언트"]
        
        if tier_division < len(tier_names):
            return tier_names[tier_division], TIER_POINTS.get(tier_names[tier_division], 15)
    
    return None, None

@bot.event
async def on_ready():
    print(f'팀 짜기 봇 로그인 완료: {bot.user.name}')
    load_user_data()

@bot.command()
async def 라이엇연동(ctx, *, riot_id: str):
    """
    라이엇 계정을 연동하여 자동으로 티어를 가져옵니다.
    사용법: !라이엇연동 닉네임#태그
    예시: !라이엇연동 Hide on bush#KR1
    """
    user_id = str(ctx.author.id)
    
    # 이미 연동되어 있는지 확인
    if user_id in user_data and 'riot_id' in user_data[user_id]:
        await ctx.send(f"{ctx.author.mention}님은 이미 **{user_data[user_id]['riot_id']}** 계정으로 연동되어 있습니다.\n재연동하려면 `!라이엇재연동 [닉네임#태그]`를 사용해주세요!")
        return
    
    # 라이엇 ID 파싱 (닉네임#태그)
    if '#' not in riot_id:
        await ctx.send("올바른 형식으로 입력해주세요! 예: `!라이엇연동 닉네임#KR1`")
        return
    
    game_name, tag_line = riot_id.split('#', 1)
    
    # 로딩 메시지
    loading_msg = await ctx.send(f"🔍 {riot_id} 계정 정보를 조회중입니다...")
    
    try:
        # 1. 계정 정보 조회
        account = await get_account_by_riot_id(game_name, tag_line)
        if not account:
            await loading_msg.edit(content="❌ 계정을 찾을 수 없습니다. 닉네임과 태그를 확인해주세요!")
            return
        
        puuid = account['puuid']
        
        # 2. 발로란트 MMR 정보 조회
        mmr_data = await get_valorant_mmr(puuid)
        if not mmr_data:
            await loading_msg.edit(content="❌ 발로란트 전적 정보를 가져올 수 없습니다. 나중에 다시 시도해주세요.")
            return
        
        # 3. 최고 티어 추출
        tier_name, tier_point = get_highest_tier_from_mmr_data(mmr_data)
        
        if not tier_name:
            await loading_msg.edit(content="❌ 랭크 기록을 찾을 수 없습니다. 최소 1게임 이상 경쟁전을 플레이해주세요!")
            return
        
        # 4. 데이터 저장
        user_data[user_id] = {
            "name": ctx.author.display_name,
            "tier": tier_name,
            "point": tier_point,
            "riot_id": riot_id,
            "puuid": puuid,
            "game_name": game_name,
            "tag_line": tag_line
        }
        save_user_data()
        
        # 5. 성공 메시지
        embed = discord.Embed(
            title="✅ 라이엇 계정 연동 완료!",
            color=0x2ecc71
        )
        embed.add_field(name="라이엇 ID", value=riot_id, inline=True)
        embed.add_field(name="최고 티어", value=f"{tier_name} ({tier_point}pt)", inline=True)
        embed.set_footer(text="이제 !등록 명령어로 내전에 참가할 수 있습니다!")
        
        await loading_msg.edit(content=None, embed=embed)
        
    except Exception as e:
        await loading_msg.edit(content=f"❌ 오류가 발생했습니다: {str(e)}")
        print(f"Error in 라이엇연동: {e}")

@bot.command()
async def 라이엇재연동(ctx, *, riot_id: str):
    """
    라이엇 계정을 재연동하여 티어를 업데이트합니다.
    사용법: !라이엇재연동 닉네임#태그
    """
    user_id = str(ctx.author.id)
    
    # 라이엇 ID 파싱
    if '#' not in riot_id:
        await ctx.send("올바른 형식으로 입력해주세요! 예: `!라이엇재연동 닉네임#KR1`")
        return
    
    game_name, tag_line = riot_id.split('#', 1)
    
    # 로딩 메시지
    loading_msg = await ctx.send(f"🔄 {riot_id} 계정 정보를 업데이트중입니다...")
    
    try:
        # 계정 정보 및 MMR 조회
        account = await get_account_by_riot_id(game_name, tag_line)
        if not account:
            await loading_msg.edit(content="❌ 계정을 찾을 수 없습니다.")
            return
        
        puuid = account['puuid']
        mmr_data = await get_valorant_mmr(puuid)
        if not mmr_data:
            await loading_msg.edit(content="❌ 전적 정보를 가져올 수 없습니다.")
            return
        
        tier_name, tier_point = get_highest_tier_from_mmr_data(mmr_data)
        
        if not tier_name:
            await loading_msg.edit(content="❌ 랭크 기록을 찾을 수 없습니다.")
            return
        
        # 기존 데이터 저장 (비교용)
        old_tier = user_data.get(user_id, {}).get('tier', 'N/A')
        old_point = user_data.get(user_id, {}).get('point', 0)
        
        # 데이터 업데이트
        user_data[user_id] = {
            "name": ctx.author.display_name,
            "tier": tier_name,
            "point": tier_point,
            "riot_id": riot_id,
            "puuid": puuid,
            "game_name": game_name,
            "tag_line": tag_line
        }
        save_user_data()
        
        # 참가자 명단에도 반영
        if ctx.author.id in players:
            players[ctx.author.id]['tier'] = tier_name
            players[ctx.author.id]['point'] = tier_point
        
        # 결과 메시지
        embed = discord.Embed(
            title="✅ 계정 재연동 완료!",
            color=0x3498db
        )
        embed.add_field(name="라이엇 ID", value=riot_id, inline=False)
        embed.add_field(name="이전 티어", value=f"{old_tier} ({old_point}pt)", inline=True)
        embed.add_field(name="현재 티어", value=f"{tier_name} ({tier_point}pt)", inline=True)
        
        await loading_msg.edit(content=None, embed=embed)
        
    except Exception as e:
        await loading_msg.edit(content=f"❌ 오류가 발생했습니다: {str(e)}")
        print(f"Error in 라이엇재연동: {e}")

@bot.command()
async def 티어갱신(ctx):
    """연동된 라이엇 계정의 티어를 자동으로 갱신합니다."""
    user_id = str(ctx.author.id)
    
    if user_id not in user_data or 'puuid' not in user_data[user_id]:
        await ctx.send("라이엇 계정이 연동되어 있지 않습니다! `!라이엇연동 [닉네임#태그]`로 먼저 연동해주세요.")
        return
    
    loading_msg = await ctx.send("🔄 티어 정보를 갱신중입니다...")
    
    try:
        puuid = user_data[user_id]['puuid']
        mmr_data = await get_valorant_mmr(puuid)
        
        if not mmr_data:
            await loading_msg.edit(content="❌ 전적 정보를 가져올 수 없습니다.")
            return
        
        tier_name, tier_point = get_highest_tier_from_mmr_data(mmr_data)
        
        if not tier_name:
            await loading_msg.edit(content="❌ 랭크 기록을 찾을 수 없습니다.")
            return
        
        old_tier = user_data[user_id]['tier']
        old_point = user_data[user_id]['point']
        
        # 티어 업데이트
        user_data[user_id]['tier'] = tier_name
        user_data[user_id]['point'] = tier_point
        save_user_data()
        
        # 참가자 명단에도 반영
        if ctx.author.id in players:
            players[ctx.author.id]['tier'] = tier_name
            players[ctx.author.id]['point'] = tier_point
        
        if old_tier == tier_name:
            await loading_msg.edit(content=f"✅ 티어가 확인되었습니다: **{tier_name}** ({tier_point}pt)")
        else:
            await loading_msg.edit(content=f"✅ 티어가 갱신되었습니다: **{old_tier}({old_point}pt)** → **{tier_name}({tier_point}pt)**")
    
    except Exception as e:
        await loading_msg.edit(content=f"❌ 오류가 발생했습니다: {str(e)}")
        print(f"Error in 티어갱신: {e}")

@bot.command()
async def 티어(ctx, 티어명: str):
    """자신의 티어를 수동으로 등록합니다. 예: !티어 레디언트"""
    user_id = str(ctx.author.id)
    
    # 이미 티어가 등록되어 있는 경우
    if user_id in user_data:
        await ctx.send(f"{ctx.author.mention}님은 이미 **{user_data[user_id]['tier']}** 티어로 등록되어 있습니다.\n티어를 변경하려면 `!티어변경 [새티어]`를 사용해주세요!")
        return
    
    if 티어명 not in TIER_POINTS:
        await ctx.send(f"올바른 티어를 입력해주세요!\n`!티어표` 명령어로 사용 가능한 티어를 확인하세요.")
        return
    
    point = TIER_POINTS[티어명]
    
    user_data[user_id] = {
        "name": ctx.author.display_name,
        "tier": 티어명,
        "point": point
    }
    save_user_data()
    
    await ctx.send(f"{ctx.author.mention}님의 티어가 **{티어명}** ({point}pt)로 등록되었습니다!")

@bot.command()
async def 티어변경(ctx, 티어명: str):
    """자신의 티어를 수동으로 변경합니다. 예: !티어변경 다이아"""
    user_id = str(ctx.author.id)
    
    if user_id not in user_data:
        await ctx.send(f"{ctx.author.mention}님은 등록된 티어가 없습니다.\n먼저 `!티어 [티어명]`으로 등록해주세요!")
        return
    
    if 티어명 not in TIER_POINTS:
        await ctx.send(f"올바른 티어를 입력해주세요!\n`!티어표` 명령어로 사용 가능한 티어를 확인하세요.")
        return
    
    old_tier = user_data[user_id]['tier']
    old_point = user_data[user_id]['point']
    new_point = TIER_POINTS[티어명]
    
    user_data[user_id]['tier'] = 티어명
    user_data[user_id]['point'] = new_point
    save_user_data()
    
    if ctx.author.id in players:
        players[ctx.author.id]['tier'] = 티어명
        players[ctx.author.id]['point'] = new_point
        await ctx.send(f"{ctx.author.mention}님의 티어가 **{old_tier}({old_point}pt)** → **{티어명}({new_point}pt)**로 변경되었습니다!\n참가 명단에도 자동 변경되었습니다.")
    else:
        await ctx.send(f"{ctx.author.mention}님의 티어가 **{old_tier}({old_point}pt)** → **{티어명}({new_point}pt)**로 변경되었습니다!")

@bot.command()
async def 티어표(ctx):
    """티어별 점수표를 보여줍니다."""
    embed = discord.Embed(
        title="발로란트 티어 점수표",
        description="각 티어별 포인트 정보입니다.",
        color=0xe74c3c
    )
    
    tier_info = [
        ("아이언", "5pt"),
        ("브론즈", "10pt"),
        ("실버", "15pt"),
        ("골드", "20pt"),
        ("플래티넘", "25pt"),
        ("다이아몬드", "35pt"),
        ("초월자", "40pt"),
        ("불멸", "45pt"),
        ("레디언트", "55pt")
    ]
    
    tier_text = "\n".join([f"{name} : **{pt}**" for name, pt in tier_info])
    embed.add_field(name="티어 목록", value=tier_text, inline=False)
    embed.set_footer(text="!라이엇연동 [닉네임#태그] 또는 !티어 [티어명]으로 등록하세요!")
    
    await ctx.send(embed=embed)

@bot.command()
async def 내정보(ctx):
    """자신의 등록된 티어 정보를 확인합니다."""
    user_id = str(ctx.author.id)
    
    if user_id not in user_data:
        await ctx.send("등록된 티어 정보가 없습니다. `!라이엇연동 [닉네임#태그]` 또는 `!티어 [티어명]`으로 먼저 등록해주세요!")
        return
    
    info = user_data[user_id]
    embed = discord.Embed(
        title=f"👤 {ctx.author.display_name}님의 정보",
        color=0x9b59b6
    )
    embed.add_field(name="티어", value=info['tier'], inline=True)
    embed.add_field(name="포인트", value=f"{info['point']}pt", inline=True)
    
    if 'riot_id' in info:
        embed.add_field(name="라이엇 ID", value=info['riot_id'], inline=False)
        embed.set_footer(text="!티어갱신 명령어로 최신 티어로 업데이트할 수 있습니다!")
    
    await ctx.send(embed=embed)

@bot.command()
async def 등록(ctx):
    """게임에 참가 등록합니다. 티어가 미리 등록되어 있어야 합니다."""
    user_id = str(ctx.author.id)
    
    # 티어 정보 확인
    if user_id not in user_data:
        await ctx.send(f"{ctx.author.mention}님은 티어 정보가 없습니다! 먼저 `!라이엇연동 [닉네임#태그]` 또는 `!티어 [티어명]`으로 등록해주세요.")
        return
    
    # 이미 등록되어 있는지 확인
    if ctx.author.id in players:
        await ctx.send(f"{ctx.author.mention} 이미 등록되어 있습니다!")
        return 
    
    # 게임 참가 등록
    info = user_data[user_id]
    players[ctx.author.id] = {
        "name": ctx.author.display_name, 
        "point": info['point'], 
        "tier": info['tier'],
        "mention": ctx.author.mention
    }
    
    await ctx.send(f"{ctx.author.mention}님 ({info['tier']} - {info['point']}pt) 등록 완료! (현재 {len(players)}/10명)")

@bot.command()
async def 명단(ctx):
    """임베드 형식으로 명단 출력"""
    if not players:
        await ctx.send("현재 등록된 인원이 없습니다.")
        return
    
    sorted_players = sorted(players.values(), key=lambda x: x['point'], reverse=True)
    embed = discord.Embed(
        title="참가자 명단",
        description="포인트 높은 순으로 정렬된 목록입니다.",
        color=0x3498db 
    )
    
    list_text = ""
    for i, p in enumerate(sorted_players, 1):
        list_text += f"**{i}.** {p['mention']} ── `{p['tier']}` ({p['point']}pt)\n"
    
    embed.add_field(name="리스트", value=list_text, inline=False)
    embed.set_footer(text=f"총 인원: {len(players)}명")
    
    await ctx.send(embed=embed)

@bot.command()
async def 취소(ctx):
    """자신의 게임 참가를 취소합니다."""
    if ctx.author.id in players:
        del players[ctx.author.id]
        await ctx.send(f"{ctx.author.mention} 취소되었습니다.")
    else:
        await ctx.send("등록되어 있지 않습니다.")

@bot.command()
async def 팀짜기(ctx):
    """등록된 10명을 점수 합이 비슷하게 5:5로 자동 배정합니다."""
    if len(players) < 10:
        await ctx.send(f"인원이 부족합니다! (현재 {len(players)}/10명)")
        return

    player_ids = list(players.keys())
    best_division = None
    min_diff = float('inf')

    for team_a_ids in itertools.combinations(player_ids, 5):
        team_a_ids = list(team_a_ids)
        team_b_ids = [p_id for p_id in player_ids if p_id not in team_a_ids]
        
        sum_a = sum(players[p_id]['point'] for p_id in team_a_ids)
        sum_b = sum(players[p_id]['point'] for p_id in team_b_ids)
        
        diff = abs(sum_a - sum_b)
        if diff < min_diff:
            min_diff = diff
            best_division = (team_a_ids, team_b_ids, sum_a, sum_b)

    if best_division:
        team_a_ids, team_b_ids, total_a, total_b = best_division
        
        embed = discord.Embed(
            title="밸런스",
            description=f"점수 차이: **{min_diff}pt**",
            color=0x2ecc71
        )
        
        team_a_text = "\n".join([f"{players[p_id]['mention']} ({players[p_id]['tier']})" for p_id in team_a_ids])
        embed.add_field(name=f"🔴 공격팀 ({total_a}pt)", value=team_a_text, inline=True)
        
        team_b_text = "\n".join([f"{players[p_id]['mention']} ({players[p_id]['tier']})" for p_id in team_b_ids])
        embed.add_field(name=f"🔵 수비팀 ({total_b}pt)", value=team_b_text, inline=True)
        
        await ctx.send(embed=embed)

@bot.command()
async def 초기화(ctx):
    """게임 참가 명단 전체 삭제 (티어 정보는 유지됨)"""
    players.clear()
    await ctx.send("참가자 명단이 초기화되었습니다.")

@bot.command()
async def 맵(ctx):
    """발로란트 맵을 무작위로 선택합니다."""
    maps = [
        "스플릿", "바인드", "헤이븐", "어센트", "아이스박스", "브리즈", 
        "프랙처", "펄", "로터스", "선셋", "어비스", "코로드"
    ]
    selected_map = random.choice(maps)
    await ctx.send(f"선택된 맵: **[{selected_map}]** 입니다!")

@bot.command()
async def 명령어(ctx):
    """모든 명령어를 하나의 상자에 깔끔하게 보여줍니다."""
    embed = discord.Embed(
        title="발로란트 내전 봇 명령어",
        description="모든 명령어는 '!'으로 시작합니다!",
        color=0xf1c40f 
    )
    
    embed.add_field(
        name="라이엇 API 연동 (추천)", 
        value=(
            "**!라이엇연동 [닉네임#태그]** : 라이엇 계정 연동 (자동 티어)\n"
            "```예시: !라이엇연동 Hide on bush#KR1```\n"
            "**!라이엇재연동 [닉네임#태그]** : 계정 재연동\n"
            "**!티어갱신** : 연동된 계정 티어 자동 업데이트\n\n"
        ), 
        inline=False
    )
    
    embed.add_field(
        name="수동 티어 등록", 
        value=(
            "**!티어 [티어명]** : 티어 수동 등록 (최초 1회)\n"
            "```예시: !티어 레디언트```\n"
            "**!티어변경 [티어명]** : 등록된 티어 수정\n"
            "```예시: !티어변경 다이아```\n"
            "**!티어표** : 티어별 점수표 확인\n"
            "**!내정보** : 등록된 정보 확인\n\n"
        ), 
        inline=False
    )
    
    embed.add_field(
        name="게임 참가", 
        value=(
            "**!등록** : 내전 참가 신청\n"
            "**!취소** : 참가 신청 취소\n"
            "**!명단** : 현재 참가자 목록 확인\n\n"
        ), 
        inline=False
    )
    
    embed.add_field(
        name="팀 구성", 
        value=(
            "**!팀짜기** : 10명 기준 자동 밸런스 5vs5 팀 생성\n"
            "**!초기화** : 참가자 명단 초기화\n"
            "**!맵** : 랜덤 맵 선택\n\n"
        ), 
        inline=False
    )
    
    embed.set_footer(text="라이엇 연동을 사용하면 자동으로 최고 티어가 등록됩니다!")
    await ctx.send(embed=embed)

# 봇 실행
if __name__ == "__main__":
    # 여기에 디스코드 봇 토큰을 입력하세요
    DISCORD_BOT_TOKEN = 'MTQ2NzkyNDU0MzUwMTc2MjY3MQ.GyBDRW.HDWiDdr2BNPOwxbpKzGGKeTKSnS_cLvNMi8F94'
    bot.run(DISCORD_BOT_TOKEN)
