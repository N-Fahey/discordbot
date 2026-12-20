import asyncio
import base64
import io

import openai
from discord import File
from discord.ext import commands

#########################
#       Extension       #
#########################

class ai_responses(commands.Cog):
    def __init__(self,bot):
        self.bot = bot

    #########################
    #    EVENT LISTENERS    #
    #########################

    #Handle bot mentions
    @commands.Cog.listener()
    async def on_bot_mentioned(self, message):
        if not self.bot.ai_toggle: return

        #Check if message is reply to an existing bot msg (conversation trigger)
        is_reply = True if message.reference is not None else False

        #Start simulating typing for extra immersion
        async with message.channel.typing():
            if self.bot.user.mention in message.content:
                prompt = message.content[len(self.bot.user.mention):].strip()
            else:
                prompt = message.content

            openai.api_key = self.bot.ai_key
            max_tokens = self.bot.ai_tokens_default
            model = self.bot.ai_model

            #Pretty pictures :)
            if prompt.lower().startswith("draw "):
                prompt = prompt[5:]
                self.bot.dispatch("ai_image", message, prompt)
                return

            #Check moderation first
            try:
                moderation_response = openai.moderations.create(
                    input=prompt
                )
            except openai.RateLimitError:
                await message.reply("Can't help with this mate, fish ran out of Money :(")
                return
            except Exception:
                await message.reply("Something went wrong :(")
                return

            #If it's naughty, then stop, and log reason
            if moderation_response.results[0].flagged:
                naughty_string = ''
                for category,flag in moderation_response.results[0].categories:
                    if flag:
                        naughty_string += category + ","
                naughty_string = naughty_string[:-1]
            
                self.bot.dispatch('log',
                f"OpenAI: {message.author} attempted to use AI but was moderated on input: '{prompt}'. Flagged categories: {naughty_string}")
                await message.reply("I'm not responding to that")
                return


            #Give fish extra powers! wow lucky fish !
            if message.author.id == 195114381820952577:
                max_tokens = self.bot.ai_tokens_fish

            #Check if message is a response & create conversation
            ai_messages= [{"role":"system", "content":self.bot.ai_sysprompt}]
            if is_reply:
                res = await self.bot.api.get_conversation(message.reference.message_id)
                
                conversation = res['json']['conversation']
                conversation_id = conversation[0]['conversation_id']

                for line in conversation:
                    ai_messages.append({
                        'role':'assistant' if not line['user_id'] else 'user',
                        'content':line['text']
                    })

            else:
                conversation_id = message.id
            
            ai_messages.append({"role":"user", "content":prompt})
            #Create the response
            try:
                response = openai.chat.completions.create(
                    model=model,
                    #prompt=prompt,
                    messages=ai_messages,
                    max_completion_tokens=max_tokens)
            except Exception as e:
                await message.reply("Something broke :(")
                self.bot.dispatch('log', f"OpenAI: Error generating response for {message.author}: {e}")
                return

            response_text = response.choices[0].message.content.strip()[:2000]

            self.bot.dispatch('log',
            f"OpenAI: {message.author} used the AI. Sent prompt: '{prompt}', Response: '{response_text}, Usage(promt,reply,total): {response.usage.prompt_tokens}, {response.usage.completion_tokens}, {response.usage.total_tokens}")

            await self.bot.api.ai_add_usage(message.author.id, 'text', response.usage.total_tokens)
            await self.bot.api.ai_add_message(message.author.id, conversation_id, message.id, prompt)

        #Stop typing, and send reply 
        reply_message = await message.reply(response_text)
        #Add the bot reply to the log
        await self.bot.api.ai_add_message(None, conversation_id, reply_message.id, response_text)

    #Image generation
    @commands.Cog.listener()
    async def on_ai_image(self, message, prompt):
        placeholder = await message.reply("Generating image... ⏳")

        async with openai.AsyncOpenAI(api_key=self.bot.ai_key) as client:
            try:
                async with asyncio.timeout(45):
                    response = await client.images.generate(
                        model="gpt-image-2.6-flare",
                        prompt=prompt,
                        n=1,
                        size="1024x1024")
            except TimeoutError:
                await placeholder.edit(
                    content="Image generation timed out after 45 seconds.")
                return
            except openai.BadRequestError as e:
                if e.code in {"content_policy_violation", "moderation_blocked"}:
                    self.bot.dispatch('log',
                    f"OpenAI: {message.author} attempted to use image AI but was moderated on input: '{prompt}'. Error: '{e}'")
                    await placeholder.edit(content="I'm not responding to that")
                else:
                    self.bot.dispatch(
                        'log',
                        f"OpenAI: Error generating image for {message.author}: {e}")
                    await placeholder.edit(content="Something went wrong :(")
                return
            except openai.OpenAIError as e:
                self.bot.dispatch(
                    'log',
                    f"OpenAI: Error generating image for {message.author}: {e}")
                await placeholder.edit(content="Something went wrong :(")
                return
            except Exception:
                await placeholder.edit(content="Something went wrong :(")
                return

        
        image_bytes = base64.b64decode(response.data[0].b64_json)
        
        self.bot.dispatch('log',
        f"OpenAI: {message.author} used the AI to generate an image. Prompt: '{prompt}'")
        await self.bot.api.ai_add_usage(message.author.id, 'image', response.usage.total_tokens)

        image_file = File(io.BytesIO(image_bytes), filename=f"ai_generated_image.png")
        await placeholder.edit(content=None, attachments=[image_file])
        

#########################
#      FINAL SETUP      #
#########################

async def setup(bot):
    await bot.add_cog(ai_responses(bot))
